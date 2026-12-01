"""Adapt one configured MCP read operation to the reconciliation model."""

from collections.abc import Callable
from dataclasses import dataclass
import json
import re

from .order_payment import PAYMENT_STATUSES, Payment, PaymentSourceError


@dataclass(frozen=True)
class McpPaymentLookup:
    request: Callable[[str, dict], object]
    tool: str
    id_argument: str
    order_metadata_key: str | None = None

    def __call__(self, payment_id: str) -> Payment:
        try:
            result = self.request("tools/call", {
                "name": self.tool, "arguments": {self.id_argument: payment_id},
            })
        except TimeoutError:
            raise
        except OSError:
            raise PaymentSourceError() from None

        payload = payment_payload(result)
        amount = payload.get("amount")
        status = payload.get("status")
        if payload.get("id") != payment_id or not isinstance(status, str) or status not in PAYMENT_STATUSES:
            raise PaymentSourceError()
        if not isinstance(amount, dict):
            raise PaymentSourceError()
        currency, value = amount.get("currency"), amount.get("value")
        if currency not in ("RUB", "EUR", "USD") or not isinstance(value, str):
            raise PaymentSourceError()
        if not re.fullmatch(r"[0-9]{1,18}\.[0-9]{2}", value):
            raise PaymentSourceError()

        metadata = payload.get("metadata")
        order_id = (
            metadata.get(self.order_metadata_key)
            if self.order_metadata_key is not None and isinstance(metadata, dict)
            else None
        )
        if not isinstance(order_id, str) or not order_id.strip():
            order_id = None
        return Payment(payment_id, order_id, status, int(value.replace(".", "")), currency)


def payment_payload(result: object) -> dict:
    if not isinstance(result, dict) or result.get("isError", False) is not False:
        raise PaymentSourceError()
    if "structuredContent" in result:
        payload = result["structuredContent"]
    else:
        content = result.get("content")
        if not isinstance(content, list) or len(content) != 1 or not isinstance(content[0], dict):
            raise PaymentSourceError()
        item = content[0]
        if item.get("type") != "text" or not isinstance(item.get("text"), str):
            raise PaymentSourceError()
        try:
            payload = json.loads(item["text"])
        except ValueError:
            raise PaymentSourceError() from None
    if not isinstance(payload, dict):
        raise PaymentSourceError()
    return payload
