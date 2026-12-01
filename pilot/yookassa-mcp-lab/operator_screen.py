"""Private Bellezza operator screen, accessed through an SSH tunnel."""

import argparse
from base64 import b64encode
import getpass
import hmac
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import secrets
from urllib.parse import parse_qs
import warnings

from reconcile_order import load_orders
from business_agent.mcp_payment import McpPaymentLookup
from business_agent.order_payment import reconcile
from business_agent.yookassa_mcp import YooKassaPaymentRequest

OUTCOMES = {
    "matched": "Данные совпадают",
    "mismatch": "Найдено расхождение",
    "insufficient_data": "Не хватает данных",
    "tool_error": "Ошибка источника",
}
STATUSES = {
    "awaiting_payment": "Ожидает оплаты",
    "paid": "Оплачен",
    "succeeded": "Успешен",
    "pending": "Ожидает оплаты",
    "waiting_for_capture": "Ожидает подтверждения",
    "canceled": "Отменён",
}


def entry_details(label, entry):
    if entry is None:
        return ""
    whole, fractional = divmod(entry.amount_minor, 100)
    return (
        f"<dt>{label}</dt><dd>{STATUSES[entry.status]}, "
        f"{whole},{fractional:02d} {escape(entry.currency)}</dd>"
    )


def page(order_id="", review=None, error=""):
    report = ""
    if review is not None:
        report = f"""
        <section>
          <h2>{OUTCOMES[review.outcome]}</h2>
          <p>{escape(review.reason)}</p>
          <dl>{entry_details("Заказ", review.order)}{entry_details("Платёж", review.payment)}</dl>
          <p><strong>Следующий шаг</strong><br>{escape(review.next_step)}</p>
        </section>"""
    feedback = f'<p role="alert">{escape(error)}</p>' if error else ""
    return f"""<!doctype html>
<html lang="ru">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Сверка заказов | Bellezza</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: #e9f2f1; color: #172f32; font: 1rem/1.5 system-ui, sans-serif; }}
  main {{ max-width: 46rem; margin: auto; padding: 3rem 1rem; }}
  h1 {{ font: 2.5rem Georgia, serif; margin: .25rem 0 1.5rem; }}
  label, dt {{ display: block; font-weight: 600; }}
  input, button {{ border-radius: .5rem; padding: .65rem .85rem; font: inherit; }}
  input {{ margin: .5rem .3rem .5rem 0; border: 1px solid #547476; width: min(100%, 16rem); }}
  button {{ border: 1px solid #183d42; background: #183d42; color: #fff; cursor: pointer; }}
  section {{ margin-top: 1.5rem; padding: 1.2rem; background: #fff; border-radius: .75rem; }}
  h2 {{ margin-top: 0; }}
  dd {{ margin: 0 0 .5rem; }}
</style>
<main>
  <div>Bellezza</div>
  <h1>Сверка заказов</h1>
  <p>Платежи тестового магазина ЮКассы</p>
  <form method="post" action="/">
    <label for="order-id">Номер заказа</label>
    <input id="order-id" name="order_id" value="{escape(order_id)}"
           required maxlength="64" autocomplete="off">
    <button>Сверить</button>
  </form>
  {feedback}
  {report}
</main>
"""


def create_server(port, orders, find_payment, password):
    authorization = b"Basic " + b64encode(f"operator:{password}".encode("ascii"))

    class OperatorHandler(BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, *_args):
            pass

        def respond(self, status, body="", challenge=False):
            payload = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
                             "frame-ancestors 'none'; base-uri 'none'")
            if challenge:
                self.send_header("WWW-Authenticate", 'Basic realm="Bellezza operator"')
            self.end_headers()
            self.wfile.write(payload)

        def allowed(self):
            if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                self.respond(400)
                return False
            credentials = self.headers.get("Authorization", "").encode("latin-1")
            if not hmac.compare_digest(credentials, authorization):
                self.respond(401, challenge=True)
                return False
            if self.path != "/":
                self.respond(404)
                return False
            return True

        def do_GET(self):
            if self.allowed():
                self.respond(200, page())

        def do_POST(self):
            if not self.allowed():
                return
            if self.headers.get("Origin") != f"http://127.0.0.1:{self.server.server_port}":
                self.respond(403)
                return
            if self.headers.get_content_type() != "application/x-www-form-urlencoded":
                self.respond(415)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024:
                    raise ValueError()
                data = parse_qs(self.rfile.read(length).decode("ascii"),
                                strict_parsing=True, errors="strict", max_num_fields=1)
                order_id, = data["order_id"]
                order_id = order_id.strip()
                if not 0 < len(order_id) <= 64 or not order_id.isprintable():
                    raise ValueError()
            except (KeyError, ValueError):
                self.respond(400, page(error="Проверьте номер заказа."))
                return
            result = reconcile(order_id, orders.get, find_payment, trust_order_payment_id=True)
            self.respond(200, page(order_id, result))

    return ThreadingHTTPServer(("127.0.0.1", port), OperatorHandler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orders", type=Path, required=True, help="Private JSON order file")
    parser.add_argument("--port", type=int, default=8765, help="Port on both ends of the SSH tunnel")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("--port must be between 1024 and 65535")
    try:
        path = args.orders.resolve(strict=True)
        if path.is_relative_to((Path.home() / "www").resolve()) or not path.is_file():
            raise ValueError()
        orders = load_orders(path)
    except (OSError, ValueError, TypeError):
        parser.exit(2, "Проверьте формат и права файла заказов и разместите его вне ~/www.\n")

    try:
        warnings.simplefilter("error", getpass.GetPassWarning)
        token = getpass.getpass("Токен MCP тестового магазина: ").strip()
        lookup = McpPaymentLookup(YooKassaPaymentRequest(token), "get_payment", "id")
    except (getpass.GetPassWarning, EOFError, ValueError):
        parser.exit(2, "Нужен токен MCP тестового магазина, введённый в терминале.\n")

    password = secrets.token_urlsafe(24)
    try:
        server = create_server(args.port, orders, lookup, password)
    except OSError:
        parser.exit(2, "Не удалось запустить экран. Проверьте порт SSH-туннеля.\n")
    with server:
        print(f"Откройте http://127.0.0.1:{args.port}/ в браузере.", flush=True)
        print(f"Логин: operator\nПароль для этой сессии: {password}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
