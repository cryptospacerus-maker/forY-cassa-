import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "pilot/yookassa-mcp-lab/reconcile_order.py"
SPEC = importlib.util.spec_from_file_location("bellezza_reconcile_order", SCRIPT)
reconcile_order = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reconcile_order)


class CheckoutTests(unittest.TestCase):
    def test_operator_reads_checkout_order_and_original_order_file(self):
        order = {
            "id": "TEST-1", "status": "awaiting_payment", "amount_minor": 1000,
            "currency": "RUB", "payment_id": "test-payment-id",
        }
        ledger = {
            "schema": "bellezza-test-checkout-v1",
            "checkouts": {"TEST-1": {"order": order, "items": [], "key": "checkout-only"}},
        }
        with TemporaryDirectory() as directory:
            file = Path(directory) / "orders.json"
            file.touch(mode=0o600)
            for data in ([order], ledger):
                with self.subTest(data=data):
                    file.write_text(json.dumps(data), encoding="utf-8")
                    self.assertEqual(reconcile_order.load_orders(file)["TEST-1"].payment_id, "test-payment-id")

    @unittest.skipUnless(shutil.which("php"), "PHP CLI is needed for the checkout regression")
    def test_payment_creation_and_retry(self):
        result = subprocess.run(
            ["php", str(ROOT / "tests/test_bellezza_checkout.php")],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
