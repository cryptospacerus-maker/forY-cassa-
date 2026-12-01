"""Run Bellezza reconciliation as an ordinary SSH command."""

from dataclasses import asdict
import argparse
import json
import os
from pathlib import Path
import select
import shlex
import subprocess
import sys
from threading import Lock
from time import monotonic

from reconcile_order import load_orders
from business_agent.mcp_payment import McpPaymentLookup
from business_agent.order_payment import Order, Payment, Review, reconcile
from business_agent.yookassa_mcp import YooKassaPaymentRequest

PREFIX = b"BELLEZZA "
MAX_LINE = 16_384


class OperatorConnectionError(Exception):
    """The remote reconciliation command is unavailable."""


class SshReconciliation:
    def __init__(self, host, directory, orders, remote_python="python3.10"):
        command = f"cd {shlex.quote(directory)} && exec " + shlex.join([
            remote_python, "pilot/yookassa-mcp-lab/operator_ssh.py", "--orders", str(orders),
        ])
        self.process = subprocess.Popen(
            ["ssh", "-T", "-o", "ConnectTimeout=10", "-o", "ClearAllForwardings=yes",
             "--", host, command],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0,
        )
        self.pending = b""
        self.lock = Lock()

    def receive(self, timeout):
        deadline = monotonic() + timeout
        try:
            while True:
                line, separator, remainder = self.pending.partition(b"\n")
                if separator:
                    self.pending = remainder
                    if line.startswith(PREFIX):
                        reply = json.loads(line[len(PREFIX):])
                        if not isinstance(reply, dict):
                            raise ValueError()
                        return reply
                    continue
                remaining = deadline - monotonic()
                if remaining <= 0 or len(self.pending) >= MAX_LINE:
                    raise OperatorConnectionError()
                if not select.select([self.process.stdout], [], [], remaining)[0]:
                    raise OperatorConnectionError()
                data = os.read(self.process.stdout.fileno(), MAX_LINE - len(self.pending))
                if not data:
                    raise OperatorConnectionError()
                self.pending += data
        except (OSError, ValueError):
            raise OperatorConnectionError() from None

    def send(self, message):
        try:
            payload = json.dumps(message).encode("ascii") + b"\n"
            if len(payload) > 4096 or self.process.stdin.write(payload) != len(payload):
                raise OperatorConnectionError()
        except (OSError, ValueError):
            raise OperatorConnectionError() from None

    def start(self, read_token):
        if self.receive(120) != {"ready": True}:
            raise OperatorConnectionError()
        self.send({"token": read_token()})
        if self.receive(10) != {"configured": True}:
            raise OperatorConnectionError()

    def review(self, order_id):
        with self.lock:
            try:
                self.send({"order_id": order_id})
                reply = self.receive(40)
                order = Order(**reply["order"]) if reply["order"] else None
                payment = Payment(**reply["payment"]) if reply["payment"] else None
                return Review(reply["outcome"], reply["reason"], reply["next_step"], order, payment)
            except (OperatorConnectionError, KeyError, TypeError):
                self.close()
                return Review(
                    "tool_error", "Команда сверки на хостинге не ответила.",
                    "Перезапустить экран в Терминале и повторить сверку.",
                )

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process.stdin.close()
        self.process.stdout.close()


def receive_request(key):
    line = sys.stdin.buffer.readline(MAX_LINE + 1)
    if not line:
        return None
    if len(line) > MAX_LINE:
        raise ValueError()
    request = json.loads(line)
    value = request.get(key) if isinstance(request, dict) else None
    if not isinstance(value, str) or not value.isprintable():
        raise ValueError()
    return value


def send_reply(value):
    sys.stdout.buffer.write(PREFIX + json.dumps(value).encode("ascii") + b"\n")
    sys.stdout.buffer.flush()


def serve_orders(find_order, lookup_factory):
    send_reply({"ready": True})
    token = receive_request("token")
    if token is None:
        return
    lookup = lookup_factory(token)
    send_reply({"configured": True})
    while (order_id := receive_request("order_id")) is not None:
        if not 0 < len(order_id) <= 64:
            raise ValueError()
        try:
            result = reconcile(order_id, find_order, lookup, trust_order_payment_id=True)
        except (OSError, ValueError, TypeError):
            result = Review(
                "tool_error", "Файл заказов недоступен или имеет неверный формат.",
                "Проверить файл заказов на хостинге и повторить сверку.",
            )
        send_reply(asdict(result))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orders", type=Path, required=True)
    args = parser.parse_args()
    def read_orders():
        path = (Path.home() / args.orders).resolve(strict=True)
        if path.is_relative_to((Path.home() / "www").resolve()) or not path.is_file():
            raise ValueError()
        return load_orders(path)

    try:
        read_orders()
    except (OSError, ValueError, TypeError):
        parser.exit(2, "Проверьте формат и права файла заказов и разместите его вне ~/www.\n")

    def create_lookup(token):
        return McpPaymentLookup(YooKassaPaymentRequest(token), "get_payment", "id")

    try:
        serve_orders(lambda order_id: read_orders().get(order_id), create_lookup)
    except (OSError, ValueError, TypeError):
        parser.exit(2, "Сеанс сверки завершён из-за ошибки ввода или соединения.\n")


if __name__ == "__main__":
    main()
