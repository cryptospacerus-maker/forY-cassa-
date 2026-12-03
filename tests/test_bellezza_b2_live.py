import json
from pathlib import Path
import tempfile
import unittest

from docs.hackathon.rehearsal.bellezza_b2 import Offer, PROMPT, load_variants, replay
from docs.hackathon.rehearsal.bellezza_b2_live import LivePayments, TEST_AMOUNT, TEST_PAYMENT
from docs.hackathon.rehearsal.bellezza_b2_web import Session


class LivePaymentContractTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.run_dir = Path(directory.name) / "payment"
        self.payments = LivePayments("test-token", self.run_dir)
        self.calls = []
        self.payment_id = "payment-from-test-store"
        self.status = "pending"
        self.payments.request = self.respond

    def respond(self, method, params):
        if method == "tools/list":
            return {"tools": [{"name": "create_payment"}, {"name": "get_payment"}]}
        tool, arguments = params["name"], params["arguments"]
        self.calls.append((tool, arguments))
        if tool == "create_payment":
            return {"structuredContent": {
                "id": self.payment_id, "status": "pending", "amount": TEST_AMOUNT,
                "confirmation_url": "https://yoomoney.ru/checkout/example",
            }}
        self.assertEqual(tool, "get_payment")
        payment_id = arguments["id"]
        return {"structuredContent": {
            "id": payment_id, "amount": TEST_AMOUNT,
            "status": "succeeded" if payment_id == TEST_PAYMENT else self.status,
        }}

    def test_test_store_without_invoice_tools_creates_one_payment_and_checks_its_status(self):
        self.payments.preflight()
        session = Session(replay, self.payments)
        session.act("say", PROMPT)
        session.act("confirm", "missing")
        self.assertEqual(self.calls, [("get_payment", {"id": TEST_PAYMENT})])
        session.act("say", "Тогда M")
        offer_id = session.rehearsal.offer.id
        session.act("confirm", offer_id)
        session.act("confirm", offer_id)
        self.assertEqual(self.calls[1:], [("create_payment", {
            "amount": TEST_AMOUNT, "description": f"Bellezza B2 test {offer_id}",
        })])
        self.assertEqual(session.invoice.id, self.payment_id)
        self.assertEqual(json.loads((self.run_dir / "payment.json").read_text())["payment_id"],
                         self.payment_id)
        session.act("check")
        self.assertEqual(session.status, "pending")
        self.status = "succeeded"
        session.act("check")
        self.assertEqual(session.status, "paid")
        self.assertEqual(self.calls[-1], ("get_payment", {"id": self.payment_id}))
        self.assertTrue(session.invoice_trace[-1].startswith("get_payment"))

    def test_unknown_create_outcome_cannot_resend_with_same_run_directory(self):
        offer = Offer("offer", load_variants()[0])

        def time_out(method, params):
            self.calls.append(params["name"])
            raise TimeoutError()

        self.payments.request = time_out
        with self.assertRaises(TimeoutError):
            self.payments.start(offer)
        self.assertEqual(json.loads((self.run_dir / "payment.json").read_text())["status"],
                         "sending")
        with self.assertRaises(FileExistsError):
            self.payments.start(offer)
        self.assertEqual(self.calls, ["create_payment"])

    def test_selected_catalogue_variant_uses_the_same_confirmed_mcp_payment(self):
        session = Session(replay, self.payments)
        session.act("prepare", "dress/XXL")
        self.assertIsNone(session.state()["offer"])
        session.act("prepare", "trousers/L")
        offer = session.state()["offer"]
        self.assertEqual(offer["variant"]["catalog_price_minor"], 2450000)
        self.assertEqual(offer["variant"]["amount_minor"], 1000)
        self.assertEqual(self.calls, [])
        session.act("confirm", offer["id"])
        session.act("confirm", offer["id"])
        self.assertEqual([tool for tool, _ in self.calls], ["create_payment"])

    def test_model_search_filters_are_returned_without_changing_the_offer(self):
        class Model:
            def complete(self, payload):
                return '```json\n{"category":"dresses","maximum":999999,"color":"unknown"}\n```'

        session = Session(Model(), self.payments)
        session.act("prepare", "dress/L")
        offer = session.state()["offer"]
        session.act("interpret", "женственный образ")
        self.assertEqual(session.state()["search_filters"], {"category": "dresses"})
        self.assertEqual(session.state()["offer"], offer)
        self.assertEqual(self.calls, [])
