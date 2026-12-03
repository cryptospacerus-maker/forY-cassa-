"""Loopback rehearsal on the Bellezza storefront with a local invoice simulator."""

import argparse
from dataclasses import asdict, dataclass, replace
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from mimetypes import guess_type
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from bellezza_b2 import Offer, Rehearsal, load_variants, replay


@dataclass(frozen=True)
class Invoice:
    id: str
    offer: Offer
    status: str = "pending"


class InvoiceSimulator:
    def __init__(self):
        self.invoices: dict[str, Invoice] = {}

    def create_invoice(self, offer: Offer) -> Invoice:
        if offer.id not in self.invoices:
            self.invoices[offer.id] = Invoice(uuid4().hex, offer)
        return self.invoices[offer.id]

    def get_invoice(self, invoice_id: str) -> Invoice:
        return next(invoice for invoice in self.invoices.values() if invoice.id == invoice_id)

    def simulate_payment(self, invoice: Invoice) -> None:
        self.invoices[invoice.offer.id] = replace(invoice, status="paid")


class Session:
    def __init__(self):
        self.rehearsal = Rehearsal(load_variants, replay)
        self.payments = InvoiceSimulator()
        self.invoice: Invoice | None = None
        self.message = "Помогу выбрать размер и оформить тестовый заказ."
        self.status = "ready"
        self.invoice_trace: list[str] = []

    def act(self, action: str, value: str = "") -> None:
        if action == "say" and self.invoice is None:
            self.status, self.message = self.rehearsal.say(value)
        elif action == "confirm":
            if self.invoice is not None:
                return
            self.status, self.message = self.rehearsal.confirm(value)
            if self.status == "confirmed":
                offer = self.rehearsal.confirmed
                assert offer is not None
                self.invoice = self.payments.create_invoice(offer)
                self.invoice_trace.append("create_invoice · имитация")
                self.status, self.message = "pending", "Счёт готов. Можно перейти к тестовой оплате."
        elif action == "simulate_payment" and self.invoice and self.invoice.id == value:
            self.payments.simulate_payment(self.invoice)
        elif action == "check" and self.invoice:
            result = self.payments.get_invoice(self.invoice.id)
            if result.id != self.invoice.id or result.offer != self.invoice.offer:
                self.invoice_trace.append("get_invoice · имитация · расхождение")
                self.message = "Данные счёта расходятся с заказом. Оплата не подтверждена."
                return
            self.invoice_trace.append(f"get_invoice · имитация · {result.status}")
            self.status = result.status
            self.message = "Оплачено в репетиции." if self.status == "paid" else "Счёт ожидает оплаты."

    def state(self) -> dict:
        offer = self.rehearsal.offer
        return {
            "status": self.status, "message": self.message,
            "offer": asdict(offer) if offer else None,
            "invoice_id": self.invoice.id if self.invoice else None,
            "trace": [f"{role} — {result}" for role, result in self.rehearsal.trace] + self.invoice_trace,
        }


def serve(site: Path, port: int) -> None:
    site = site.resolve()
    template = (site / "index.html").read_text(encoding="utf-8")
    panel = Path(__file__).with_name("bellezza_b2_panel.html").read_text(encoding="utf-8")
    if template.count("</body>") != 1:
        raise ValueError("Шаблон витрины должен содержать один закрывающий тег body")
    storefront = template.replace("</body>", panel + "\n</body>").encode()
    sessions: dict[str, Session] = {}
    public = {"/style.css", "/app.js", "/catalog.json", "/reconciliation-data.js"}
    actions = {"say", "confirm", "simulate_payment", "check"}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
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
            session.act(action, value)
            self.send_state(session, key)

        def session(self):
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            key = cookie["b2"].value if "b2" in cookie else ""
            if key in sessions:
                return sessions[key], None
            key = uuid4().hex
            sessions[key] = Session()
            return sessions[key], key

        def send_state(self, session, key):
            content = json.dumps(session.state(), ensure_ascii=False).encode()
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, required=True, help="каталог site витрины Bellezza")
    parser.add_argument("--port", type=int, default=8767)
    args = parser.parse_args()
    serve(args.site, args.port)
