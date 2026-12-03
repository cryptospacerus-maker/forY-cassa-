"""Loopback rehearsal on the Bellezza storefront."""

import argparse
from dataclasses import asdict, replace
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import sys
from mimetypes import guess_type
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from uuid import uuid4

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from docs.hackathon.rehearsal.bellezza_b2 import Invoice, Offer, PROMPT, Rehearsal, load_variants, replay
from docs.hackathon.rehearsal.bellezza_b2_live import GigaChat, LivePayments, credentials, interpret_search
from business_agent.order_payment import PaymentSourceError


class InvoiceSimulator:
    def __init__(self):
        self.invoices: dict[str, Invoice] = {}

    def start(self, offer: Offer) -> Invoice:
        if offer.id not in self.invoices:
            self.invoices[offer.id] = Invoice(uuid4().hex, offer)
        return self.invoices[offer.id]

    def check(self, invoice: Invoice) -> Invoice:
        return self.invoices[invoice.offer.id]

    def simulate_payment(self, invoice: Invoice) -> None:
        self.invoices[invoice.offer.id] = replace(invoice, status="paid")


class Session:
    def __init__(self, model=replay, payments=None):
        self.rehearsal = Rehearsal(load_variants, model)
        self.payments = payments if payments is not None else InvoiceSimulator()
        self.live = payments is not None
        self.source = "ЮКасса MCP" if self.live else "имитация"
        self.invoice: Invoice | None = None
        self.message = "Помогу выбрать размер и оформить тестовый заказ."
        self.status = "ready"
        self.invoice_trace: list[str] = []
        self.interpreted = {}

    def act(self, action: str, value: str = "") -> None:
        if action == "interpret":
            self.interpreted = interpret_search(self.rehearsal.model, value) if self.live else {}
        elif action == "prepare":
            if self.invoice is None and self.status != "invoice_error":
                self.status, self.message = self.rehearsal.prepare_product(value)
        elif action == "say" and self.invoice is None:
            self.status, self.message = self.rehearsal.say(value)
        elif action == "confirm":
            if self.invoice is not None:
                return
            self.status, self.message = self.rehearsal.confirm(value)
            if self.status == "confirmed":
                offer = self.rehearsal.confirmed
                assert offer is not None
                try:
                    self.invoice = self.payments.start(offer)
                except (PaymentSourceError, OSError, ValueError) as error:
                    self.status = "invoice_error"
                    if isinstance(error, TimeoutError):
                        reason = "истекло время ожидания ответа"
                    elif isinstance(error, PaymentSourceError):
                        reason = str(error) or "MCP отклонил запрос или вернул неподдерживаемый ответ"
                    elif type(error) is ValueError:
                        reason = str(error).rstrip(".")
                    else:
                        reason = type(error).__name__
                    self.message = (
                        f"Создание тестового платежа остановлено ({reason}). "
                        "Сверьте историю платежей в кабинете перед повторной попыткой."
                    )
                    return
                operation = "create_payment" if self.live else "create_invoice"
                self.invoice_trace.append(f"{operation} · {self.source}")
                message = "Платёж создан. Можно открыть страницу ЮКассы." if self.live else "Счёт готов. Можно перейти к тестовой оплате."
                self.status, self.message = "pending", message
        elif action == "simulate_payment" and not self.live and self.invoice and self.invoice.id == value:
            self.payments.simulate_payment(self.invoice)
        elif action == "check" and self.invoice:
            try:
                result = self.payments.check(self.invoice)
                if result.id != self.invoice.id or result.offer != self.invoice.offer:
                    raise ValueError("Счёт не совпал с заказом.")
            except (PaymentSourceError, OSError, ValueError):
                self.message = "Проверка оплаты недоступна. Статус оплаты сохранён."
                return
            operation = "get_payment" if self.live else "get_invoice"
            self.invoice_trace.append(f"{operation} · {self.source} · {result.status}")
            self.status = result.status
            self.message = {
                "paid": "Тестовый платёж подтверждён ЮКассой." if self.live else "Оплачено в репетиции.",
                "pending": "Платёж ожидает подтверждения." if self.live else "Счёт ожидает оплаты.",
                "unpaid": "Тестовый платёж отменён." if self.live else "По счёту нет подтверждённой оплаты.",
            }[self.status]

    def state(self) -> dict:
        offer = self.rehearsal.offer
        return {
            "status": self.status, "message": self.message,
            "offer": asdict(offer) if offer else None,
            "live": self.live,
            "search_filters": self.interpreted,
            "invoice_id": self.invoice.id if self.invoice else None,
            "invoice_url": self.invoice.url if self.invoice else None,
            "trace": [f"{role} — {result}" for role, result in self.rehearsal.trace] + self.invoice_trace,
        }


def live_services(token, key, run_dir, ca, scope):
    payments = LivePayments(token, run_dir)
    payments.preflight()
    model = GigaChat(key, ca, scope)
    status, _ = Rehearsal(load_variants, model).say(PROMPT)
    if status != "clarify":
        raise ValueError("Проверка уточнения B2 не прошла.")
    return model, payments


def live_error(error):
    if isinstance(error, HTTPError):
        return f"GigaChat HTTP {error.code}"
    if type(error) is ValueError or isinstance(error, PaymentSourceError) and str(error):
        return str(error).rstrip(".")
    return type(error).__name__


def act_in_session(session, action, value):
    try:
        session.act(action, value)
    except ConnectionError:
        raise
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        if action == "interpret":
            session.interpreted = {}
            return
        session.status = "ready"
        session.message = "GigaChat не ответил. Повторите запрос."


def serve(site: Path, port: int, model=replay, payments=None, *, session_factory=None) -> None:
    site = site.resolve()
    template = (site / "index.html").read_text(encoding="utf-8")
    panel = Path(__file__).with_name("bellezza_b2_panel.html").read_text(encoding="utf-8")
    if template.count("</body>") != 1:
        raise ValueError("Шаблон витрины должен содержать один закрывающий тег body")
    storefront = template.replace("</body>", panel + "\n</body>").encode()
    sessions = {}
    if session_factory is None:
        session_factory = lambda: Session(model, payments)
    public = {"/style.css", "/app.js", "/catalog.json", "/reconciliation-data.js", "/discovery.js"}
    actions = {"say", "confirm", "simulate_payment", "check", "interpret", "prepare"}

    class Handler(BaseHTTPRequestHandler):
        def valid_host(self):
            if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                self.send_error(400)
                return False
            return True

        def do_GET(self):
            if not self.valid_host():
                return
            path = urlsplit(self.path).path
            if path == "/":
                self.send_data(storefront, "text/html; charset=utf-8")
                return
            if path == "/b2":
                session, key = self.session()
                self.send_state(session, key)
                return
            file = (site / path.lstrip("/")).resolve()
            if (path in public and file.parent == site) or (
                path.startswith("/assets/") and file.is_relative_to(site / "assets")
            ):
                if file.is_file():
                    self.send_data(file.read_bytes(), guess_type(file.name)[0] or "application/octet-stream")
                    return
            self.send_error(404)

        def do_POST(self):
            if not self.valid_host():
                return
            if self.path != "/b2":
                self.send_error(404)
                return
            if self.headers.get("Content-Type") != "application/json":
                self.send_error(415)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 2048:
                    raise ValueError
                data = json.loads(self.rfile.read(length))
                action, value = data["action"], data.get("value", "")
                if not isinstance(action, str) or action not in actions or not isinstance(value, str):
                    raise ValueError
            except (KeyError, TypeError, ValueError, AttributeError):
                self.send_error(400)
                return
            session, key = self.session()
            try:
                act_in_session(session, action, value)
            except ConnectionError:
                self.send_error(502)
                return
            self.send_state(session, key)

        def session(self):
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            key = cookie["b2"].value if "b2" in cookie else ""
            if key in sessions:
                return sessions[key], None
            key = uuid4().hex
            sessions[key] = session_factory()
            return sessions[key], key

        def send_state(self, session, key):
            try:
                content = json.dumps(session.state(), ensure_ascii=False).encode()
            except ConnectionError:
                self.send_error(502)
                return
            self.send_data(content, "application/json; charset=utf-8", key)

        def send_data(self, content, mime, key=None):
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            if key:
                self.send_header("Set-Cookie", f"b2={key}; Path=/; HttpOnly; SameSite=Strict")
            self.end_headers()
            self.wfile.write(content)

    with HTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"http://127.0.0.1:{server.server_port}/#piece/dress", flush=True)
        server.serve_forever()


def choose_b2_size() -> bool:
    while choice := input("Введите «Тогда M» для выбора или Enter для выхода: ").strip():
        if choice.casefold().replace("м", "m") in {"тогда m", "m"}:
            return True
        print("Для контрольного заказа B2 выберите M. Русская буква М тоже подходит.")
    return False


def terminal_rehearsal(model, payments):
    session = Session(model, payments)
    print("B2: чёрное платье Nuit.")
    session.act("say", PROMPT)
    print(session.message)
    if not choose_b2_size():
        return
    session.act("say", "Тогда M")
    print(session.message)
    offer = session.rehearsal.offer
    if offer is None or input("Введите ПЛАТЁЖ, чтобы создать тестовый платёж на 10 ₽: ").strip().upper() not in {"ПЛАТЁЖ", "ПЛАТЕЖ"}:
        return
    session.act("confirm", offer.id)
    print(session.message)
    if session.invoice is None:
        return
    print(session.invoice.url)
    print("Откройте ссылку и используйте тестовую карту ЮКассы.")
    while input("Введите ПРОВЕРИТЬ для сверки или Enter для выхода: ").strip() == "ПРОВЕРИТЬ":
        session.act("check")
        print(session.message)
        if session.status in {"paid", "unpaid"}:
            break
    for line in session.state()["trace"]:
        print(line)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, help="каталог site витрины Bellezza")
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--live", action="store_true", help="использовать GigaChat и тестовый MCP")
    parser.add_argument("--terminal", action="store_true", help="пройти живой B2 в SSH-терминале")
    parser.add_argument("--preflight", action="store_true", help="проверить живую модель и чтение MCP")
    parser.add_argument("--run-dir", type=Path, help="новый приватный каталог для записи одного платежа")
    parser.add_argument("--gigachat-ca", type=Path, help="доверенный CA GigaChat для TLS")
    args = parser.parse_args()
    if args.terminal and (not args.live or args.preflight):
        parser.error("--terminal используется с --live.")
    if not args.preflight and not args.terminal and not args.site:
        parser.error("Укажите --site.")
    if args.live and not args.preflight and (
        args.run_dir is None or args.run_dir.exists() or not args.run_dir.parent.is_dir()
    ):
        parser.error("Укажите --run-dir: новый каталог в существующей приватной папке.")
    model, payments = replay, None
    if args.live or args.preflight:
        try:
            token = credentials("YOOKASSA_MCP_TOKEN", "Токен MCP тестового магазина: ")
            key = credentials("GIGACHAT_AUTH_KEY", "Ключ авторизации GigaChat: ")
            model, payments = live_services(
                token, key, args.run_dir, args.gigachat_ca,
                os.getenv("GIGACHAT_SCOPE", "GIGACHAT_API_PERS"),
            )
            print("MCP: инструменты доступны, известный тестовый платёж прочитан.", flush=True)
            print("GigaChat-2: получен живой ответ, B2 требует выбора M/L.", flush=True)
        except (PaymentSourceError, OSError, ValueError, KeyError, TypeError, IndexError, EOFError) as error:
            parser.exit(2, f"Проверка живого режима остановлена: {live_error(error)}.\n")
    if args.terminal:
        try:
            terminal_rehearsal(model, payments)
        except (EOFError, KeyboardInterrupt):
            print("\nСеанс завершён.")
    elif not args.preflight:
        serve(args.site, args.port, model, payments)
