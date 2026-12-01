from base64 import b64encode
from http.client import HTTPConnection
from pathlib import Path
import sys
from threading import Thread
import unittest
from unittest.mock import Mock

from business_agent.order_payment import Order, Payment

LAB = Path(__file__).resolve().parents[1] / "pilot" / "yookassa-mcp-lab"
sys.path.insert(0, str(LAB))
from operator_screen import create_server


class OperatorScreenTests(unittest.TestCase):
    def setUp(self):
        self.lookup = Mock(return_value=Payment("demo-payment", None, "succeeded", 1000, "RUB"))
        orders = {"TEST-1": Order("TEST-1", "awaiting_payment", 1000, "RUB", "demo-payment")}
        self.server = create_server(0, orders, self.lookup, "offline-password")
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
