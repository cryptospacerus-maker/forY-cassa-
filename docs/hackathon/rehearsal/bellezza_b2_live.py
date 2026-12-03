"""Clients for the live GigaChat and YooKassa test-store rehearsal."""

from dataclasses import replace
from getpass import GetPassWarning, getpass
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPSHandler, Request, build_opener
from uuid import uuid4
import warnings
import ssl

from .bellezza_b2 import Invoice, Offer, load_variants
from business_agent.mcp_payment import payment_payload
from business_agent.yookassa_mcp import YooKassaMcpRequest, _NoRedirect, MAX_REPLY

# This payment was verified on the existing Bellezza test shop on Reg.ru.
TEST_PAYMENT = "32a1745e-000f-5001-9000-16ca292fcd27"
TEST_AMOUNT = {"value": "10.00", "currency": "RUB"}


def credentials(name: str, prompt: str) -> str:
    value = os.getenv(name)
    if value is None:
        if not sys.stdin.isatty():
            raise ValueError(f"{name} отсутствует. Для скрытого ввода откройте обычный терминал.")
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            value = getpass(prompt)
    if not value or not value.isascii() or not value.isprintable() or any(c.isspace() for c in value):
        raise ValueError(f"Недопустимый формат {name}.")
    return value


class GigaChat:
    def __init__(self, key: str, ca: Path | None, scope: str):
        context = ssl.create_default_context(cafile=str(ca) if ca else None)
        self.opener = build_opener(_NoRedirect(), HTTPSHandler(context=context))
        if scope not in {"GIGACHAT_API_PERS", "GIGACHAT_API_B2B", "GIGACHAT_API_CORP"}:
            raise ValueError("Неизвестный Scope GigaChat.")
        token = self._post(
            "https://ngw.devices.sberbank.ru:9443/api/v2/oauth",
            urlencode({"scope": scope}).encode(),
            {"Authorization": f"Basic {key}", "RqUID": str(uuid4()),
             "Content-Type": "application/x-www-form-urlencoded"},
        ).get("access_token")
        if not isinstance(token, str) or not token or not token.isprintable():
            raise ValueError("OAuth GigaChat не вернул токен.")
        self.token = token

    def _post(self, url, body, headers) -> dict:
        with self.opener.open(Request(url, body, headers), timeout=15) as response:
            payload = response.read(MAX_REPLY + 1)
        if len(payload) > MAX_REPLY:
            raise ValueError("Ответ GigaChat превышает допустимый размер.")
        data = json.loads(payload)
        if not isinstance(data, dict):
            raise ValueError("Неожиданный формат ответа GigaChat.")
        return data

    def __call__(self, message: str) -> str:
        sku_list = ", ".join(f"{row.sku} — {row.size}" for row in load_variants())
        payload = {
            "model": "GigaChat-2", "temperature": 0.1, "max_tokens": 150,
            "messages": [
                {"role": "system", "content": (
                    "Разбери запрос к карточке чёрного платья Nuit. Верни только JSON "
                    "с decision: select, clarify или no_match и sku: строка или null. "
                    "Если размер явно не указан, запроси уточнение. Допустимые SKU: " + sku_list
                )},
                {"role": "user", "content": message},
            ],
        }
        return self.complete(payload)

    def complete(self, payload):
        data = self._post(
            "https://api.giga.chat/v1/chat/completions",
            json.dumps(payload).encode(),
            {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        text = data["choices"][0]["message"]["content"]
        if not isinstance(text, str) or not text.strip():
            raise ValueError("GigaChat вернул пустой ответ.")
        return text


def interpret_search(model, query):
    data = model.complete({
        "model": "GigaChat-2", "temperature": 0.1, "max_tokens": 120,
        "messages": [
            {"role": "system", "content": (
                "Разбери запрос к каталогу одежды. Верни JSON-объект только с явно "
                "указанными или однозначно подразумеваемыми полями. category: outerwear, "
                "dresses, jackets, trousers, blouses, bags, perfume. color: Чёрный, "
                "Бордовый, Графитовый, Молочный, Янтарный. line: nuit, ligne, voile. "
                "Размер и бюджет проверяются приложением. Если условие нельзя выразить "
                "этими полями или оно отрицается, верни пустой объект {}."
            )},
            {"role": "user", "content": query},
        ],
    })
    try:
        result = json.loads(data.strip().removeprefix("```json").removesuffix("```").strip())
    except ValueError:
        return {}
    if not isinstance(result, dict):
        return {}
    allowed = {
        "category": {"outerwear", "dresses", "jackets", "trousers", "blouses", "bags", "perfume"},
        "color": {"Чёрный", "Бордовый", "Графитовый", "Молочный", "Янтарный"},
        "line": {"nuit", "ligne", "voile"},
    }
    return {
        key: value for key, value in result.items()
        if key in allowed and isinstance(value, str) and value in allowed[key]
    }


def checkout_url(url: object) -> str:
    if not isinstance(url, str):
        raise ValueError("ЮКасса не вернула ссылку на оплату.")
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.netloc not in {"yookassa.ru", "yoomoney.ru"}
            or not parsed.path.startswith("/") or any(c.isspace() for c in url)):
        raise ValueError("Ссылка на оплату не прошла проверку.")
    return url


class LivePayments:
    def __init__(self, token: str, run_directory: Path | None):
        self.request = YooKassaMcpRequest(token)
        self.run_directory = run_directory

    def preflight(self) -> None:
        tools = self.request("tools/list", {}).get("tools", [])
        names = {tool.get("name") for tool in tools if isinstance(tool, dict)}
        if not {"create_payment", "get_payment"} <= names:
            raise ValueError("Недоступны инструменты MCP для создания и проверки платежа.")
        payment = self._call("get_payment", {"id": TEST_PAYMENT})
        if (payment.get("id") != TEST_PAYMENT or payment.get("status") != "succeeded"
                or payment.get("amount") != TEST_AMOUNT or payment.get("test") is False):
            raise ValueError("Токен не подтвердил доступ к известному платежу тестового магазина.")

    def _call(self, tool: str, arguments: dict) -> dict:
        return payment_payload(self.request("tools/call", {"name": tool, "arguments": arguments}))

    def start(self, offer: Offer) -> Invoice:
        if offer.variant.amount_minor != 1000 or offer.variant.currency != "RUB":
            raise ValueError("Этот прогон допускает только тестовую сумму 10 ₽.")
        if self.run_directory is None:
            raise ValueError("Укажите отдельный каталог для записи прогона.")
        self.run_directory.mkdir(mode=0o700)
        ledger = self.run_directory / "payment.json"
        description = f"Bellezza B2 test {offer.id}"
        ledger.write_text(json.dumps({"offer_id": offer.id, "description": description, "status": "sending"}))
        response = self._call("create_payment", {"amount": TEST_AMOUNT, "description": description})
        payment_id = response.get("id")
        if not isinstance(payment_id, str) or not payment_id:
            raise ValueError("В ответе ЮКассы нет ID платежа.")
        ledger.write_text(json.dumps({"offer_id": offer.id, "description": description, "payment_id": payment_id}))
        if (response.get("amount") != TEST_AMOUNT or response.get("status") != "pending"
                or response.get("test") is False):
            raise ValueError("ЮКасса вернула неожиданный статус или сумму платежа.")
        return Invoice(payment_id, offer, url=checkout_url(response.get("confirmation_url")))

    def check(self, payment: Invoice) -> Invoice:
        response = self._call("get_payment", {"id": payment.id})
        if (response.get("id") != payment.id or response.get("amount") != TEST_AMOUNT
                or response.get("test") is False):
            raise ValueError("Платёж и согласованная сумма не совпадают.")
        statuses = {"succeeded": "paid", "pending": "pending", "canceled": "unpaid"}
        status = response.get("status")
        if not isinstance(status, str) or status not in statuses:
            raise ValueError("Неизвестный статус платежа.")
        return replace(payment, status=statuses[status])
