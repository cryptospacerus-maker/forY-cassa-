"""Contract checks for a newly issued test merchant with no payment history."""

import importlib
import unittest

bridge = importlib.import_module("pilot.yookassa-mcp-lab.web_checkout_mcp")


class IssuedMerchantTests(unittest.TestCase):
    def test_preflight_has_no_old_payment_dependency(self):
        class Payments:
            def request(self, method, params):
                if (method, params) != ("tools/list", {}):
                    raise AssertionError("Preflight must only fetch available tools")
                return {"tools": [{"name": "create_payment"}, {"name": "get_payment"}]}

        self.assertEqual(bridge.run(Payments(), {"operation": "preflight"}, "123456"), {"ready": True})

    def test_merchant_prefix_and_recipient_binding(self):
        class Payments:
            def _call(self, tool, arguments):
                return {"recipient": {"account_id": "123456"}, "tool": tool, "arguments": arguments}

        shop = "123456"
        created = bridge.run(Payments(), {"operation": "create", "value": "TEST-123456-0123456789abcdef"}, shop)
        self.assertEqual(created["tool"], "create_payment")
        self.assertEqual(created["arguments"]["amount"], {"value": "10.00", "currency": "RUB"})
        with self.assertRaises(ValueError):
            bridge.run(Payments(), {"operation": "create", "value": "TEST-654321-0123456789abcdef"}, shop)
        with self.assertRaises(ValueError):
            bridge.run(Payments(), {"operation": "read", "value": "00000000-0000-0000-0000-000000000001"}, "654321")
