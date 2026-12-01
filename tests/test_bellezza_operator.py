from base64 import b64encode
from http.client import HTTPConnection
from pathlib import Path
import sys
from functools import partial
from threading import Thread
import unittest
from unittest.mock import Mock

from business_agent.order_payment import Order, Payment, reconcile

LAB = Path(__file__).resolve().parents[1] / "pilot" / "yookassa-mcp-lab"
sys.path.insert(0, str(LAB))
from operator_screen import create_server


class OperatorScreenTests(unittest.TestCase):
    def setUp(self):
        self.lookup = Mock(return_value=Payment("demo-payment", None, "succeeded", 1000, "RUB"))
        orders = {"TEST-1": Order("TEST-1", "awaiting_payment", 1000, "RUB", "demo-payment")}
        review = partial(reconcile, find_order=orders.get, find_payment=self.lookup, trust_order_payment_id=True)
        self.server = create_server(0, review, "offline-password")
        self.addCleanup(self.server.server_close)
        self.thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02})
        self.thread.start()
        self.addCleanup(self.thread.join)
        self.addCleanup(self.server.shutdown)
        self.origin = f"http://127.0.0.1:{self.server.server_port}"
        self.auth = {"Authorization": "Basic " + b64encode(b"operator:offline-password").decode()}

    def request(self, method, path="/", body=None, headers=None):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.read().decode("utf-8")
        finally:
            connection.close()

    def test_requests_without_access_do_not_reach_payment_lookup(self):
        self.assertEqual(self.request("GET")[0], 401)
        self.assertEqual(self.request("GET", "/orders.json", headers=self.auth)[0], 404)
        form = {"Content-Type": "application/x-www-form-urlencoded"}
        self.assertEqual(self.request("POST", body="order_id=TEST-1",
                                      headers={**form, "Origin": self.origin})[0], 401)
        self.assertEqual(self.request("POST", body="order_id=TEST-1",
                                      headers={**form, **self.auth, "Origin": "http://other.invalid"})[0], 403)
        self.lookup.assert_not_called()

    def test_verified_request_reads_the_linked_payment(self):
        form = {**self.auth, "Origin": self.origin,
                "Content-Type": "application/x-www-form-urlencoded"}
        status, body = self.request("POST", body="order_id=UNKNOWN", headers=form)
        self.assertEqual(status, 200)
        self.assertIn("Не хватает данных", body)
        self.lookup.assert_not_called()

        status, body = self.request("POST", body="order_id=TEST-1", headers=form)
        self.assertEqual(status, 200)
        self.assertIn("Найдено расхождение", body)
        self.assertIn("Успешен, 10,00 RUB", body)
        self.assertNotIn("demo-payment", body)
        self.lookup.assert_called_once_with("demo-payment")


class SshOperatorTests(unittest.TestCase):
    def test_reads_report_through_command_stdio(self):
        import json
        import subprocess
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from operator_ssh import SshReconciliation

        script = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from operator_ssh import serve_orders
from reconcile_order import load_orders
from business_agent.order_payment import Payment

def lookup_factory(token):
    assert token == "local-test-token"
    def lookup(payment_id):
        assert payment_id == "demo-payment"
        return Payment(payment_id, None, "succeeded", 1000, "RUB")
    return lookup

serve_orders(lambda order_id: load_orders(Path(sys.argv[2])).get(order_id), lookup_factory)
"""
        private = TemporaryDirectory()
        self.addCleanup(private.cleanup)
        orders_file = Path(private.name) / "orders.json"
        orders_file.touch(mode=0o600)
        orders_file.write_text("[]", encoding="utf-8")
        process = subprocess.Popen(
            [sys.executable, "-c", script, str(LAB), str(orders_file)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0,
        )
        with patch("operator_ssh.subprocess.Popen", return_value=process) as launch:
            backend = SshReconciliation("user@hosting.example", "remote checkout", "orders.json",
                                        "/opt/reg python/bin/python3.10")
        self.addCleanup(backend.close)
        arguments = launch.call_args.args[0]
        self.assertIn("ClearAllForwardings=yes", arguments)
        self.assertNotIn("-L", arguments)
        self.assertIn("cd 'remote checkout' && exec '/opt/reg python/bin/python3.10' ", arguments[-1])
        backend.start(lambda: "local-test-token")
        self.assertEqual(backend.review("TEST-1").outcome, "insufficient_data")
        order = {"id": "TEST-1", "status": "awaiting_payment", "amount_minor": 1000,
                 "currency": "RUB", "payment_id": "demo-payment"}
        orders_file.write_text(json.dumps([order]), encoding="utf-8")
        report = backend.review("TEST-1")
        self.assertEqual(report.outcome, "mismatch")
        self.assertEqual(report.payment.amount_minor, 1000)
