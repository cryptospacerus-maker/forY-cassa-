"""Run the browser rehearsal over an ordinary SSH session."""

import argparse
import json
import os
from pathlib import Path
import re
import select
import shlex
import subprocess
import sys
from time import monotonic
from uuid import uuid4

from .bellezza_b2_live import credentials
from .bellezza_b2_web import Session, act_in_session, live_error, live_services, serve
from business_agent.order_payment import PaymentSourceError

PREFIX = b"BELLEZZA-B2 "
MAX_LINE = 128 * 1024
REPOSITORY = "https://codeload.github.com/cryptospacerus-maker/forY-cassa-/tar.gz/"


def ssh_command(host, revision, remote_python, scope):
    archive = shlex.quote(REPOSITORY + revision)
    worker = shlex.join([
        "-m", "docs.hackathon.rehearsal.bellezza_b2_ssh", "--worker", "--scope", scope,
    ])
    python_command = f"b2_python={shlex.quote(remote_python)}; "
    if remote_python == "python3.10":
        python_command += (
            'if ! command -v "$b2_python" >/dev/null 2>&1; then '
            'for candidate in /opt/python/python-3.10*/bin/python3.10; do '
            'if [ -x "$candidate" ]; then b2_python="$candidate"; break; fi; '
            'done; fi; '
        )
    setup = (
        'set -eu; umask 077; '
        'b2_dir=$(mktemp -d "$HOME/bellezza-browser.XXXXXX"); cd "$b2_dir"; '
        f'curl -fsSL --max-time 60 {archive} -o source.tar.gz; '
        'tar -xzf source.tar.gz --strip-components=1; '
        + python_command + f'exec "$b2_python" {worker}'
    )
    return [
        "ssh", "-T", "-o", "ConnectTimeout=10", "-o", "ClearAllForwardings=yes",
        "--", host, "bash -lc " + shlex.quote(setup),
    ]


def reply(data):
    sys.stdout.buffer.write(PREFIX + json.dumps(data).encode("ascii") + b"\n")
    sys.stdout.buffer.flush()


def incoming():
    line = sys.stdin.buffer.readline(MAX_LINE + 1)
    if not line:
        return None
    if len(line) > MAX_LINE:
        raise ValueError("Команда превышает допустимый размер.")
    data = json.loads(line)
    if not isinstance(data, dict):
        raise ValueError("Неожиданный формат команды.")
    return data


def run_worker(scope):
    reply({"ready": True})
    config = incoming()
    if config is None:
        return
    try:
        model, payments = live_services(
            config["token"], config["key"], Path.cwd() / "b2-live-payment-1", None, scope,
        )
    except (PaymentSourceError, OSError, ValueError, TypeError, KeyError, IndexError) as error:
        # Provider HTTP status is useful, but never send bodies or credentials.
        reply({"error": live_error(error)})
        return
    del config
    reply({"configured": True})
    sessions = {}
    while (request := incoming()) is not None:
        key, action, value = request.get("session"), request.get("action"), request.get("value", "")
        if (not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{32}", key)
                or action not in (None, "say", "confirm", "check", "interpret", "prepare")
                or not isinstance(value, str) or len(value) > 160):
            reply({"error": "Недопустимая команда B2."})
            continue
        if key not in sessions:
            sessions[key] = Session(model, payments)
        session = sessions[key]
        if action is not None:
            act_in_session(session, action, value)
        reply({"state": session.state()})


class SshWorker:
    def __init__(self, process):
        self.process = process
        self.pending = b""

    def receive(self, timeout):
        deadline = monotonic() + timeout
        try:
            while True:
                line, newline, remainder = self.pending.partition(b"\n")
                if newline:
                    self.pending = remainder
                    if line.startswith(PREFIX):
                        response = json.loads(line[len(PREFIX):])
                        if isinstance(response, dict):
                            return response
                        break
                    continue
                remaining = deadline - monotonic()
                if remaining <= 0 or len(self.pending) >= MAX_LINE:
                    break
                if not select.select([self.process.stdout], [], [], remaining)[0]:
                    break
                data = os.read(self.process.stdout.fileno(), MAX_LINE - len(self.pending))
                if not data:
                    break
                self.pending += data
        except (OSError, ValueError):
            pass
        self.close()
        raise ConnectionError("Команда на Рег.ру не ответила.")

    def send(self, data, timeout=70):
        try:
            self.process.stdin.write(json.dumps(data).encode("ascii") + b"\n")
            self.process.stdin.flush()
        except OSError:
            self.close()
            raise ConnectionError("SSH-сеанс завершился.") from None
        return self.receive(timeout)

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()


class BrowserSession:
    def __init__(self, worker):
        self.worker = worker
        self.key = uuid4().hex
        self.current = None

    def act(self, action, value):
        self.current = None
        self.refresh(action, value)

    def state(self):
        if self.current is None:
            self.refresh()
        return self.current

    def refresh(self, action=None, value=""):
        response = self.worker.send({"session": self.key, "action": action, "value": value})
        state = response.get("state")
        if not isinstance(state, dict) or state.get("live") is not True:
            raise ConnectionError("Рег.ру не вернул состояние живого прогона.")
        self.current = state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--site", type=Path)
    parser.add_argument("--ssh")
    parser.add_argument("--revision")
    parser.add_argument("--remote-python", default="python3.10")
    parser.add_argument("--scope", default=os.getenv("GIGACHAT_SCOPE", "GIGACHAT_API_PERS"))
    parser.add_argument("--port", type=int, default=8767)
    args = parser.parse_args()
    if args.worker:
        run_worker(args.scope)
        return
    if (args.site is None or not args.ssh or not args.revision
            or not re.fullmatch(r"[0-9a-f]{40}", args.revision)):
        parser.error("Укажите --site, --ssh и полный SHA в --revision.")
    if not (args.site / "index.html").is_file():
        parser.error("В папке --site отсутствует index.html.")

    command = ssh_command(args.ssh, args.revision, args.remote_python, args.scope)
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        worker = SshWorker(process)
        try:
            if worker.receive(120) != {"ready": True}:
                raise ConnectionError("Команда на Рег.ру не готова.")
            print("Рег.ру готов. Введите данные тестового магазина и GigaChat.")
            token = credentials("YOOKASSA_MCP_TOKEN", "Токен MCP тестового магазина: ")
            key = credentials("GIGACHAT_AUTH_KEY", "Ключ авторизации GigaChat: ")
            result = worker.send({"token": token, "key": key}, timeout=120)
            del token, key
            if result != {"configured": True}:
                raise ConnectionError(result.get("error", "Проверка сервисов не прошла."))
            print("Рег.ру: GigaChat и тестовый MCP отвечают. Откройте адрес в браузере.")
            serve(args.site, args.port, session_factory=lambda: BrowserSession(worker))
        except (OSError, ValueError, EOFError) as error:
            parser.exit(2, f"Браузерный прогон остановлен: {error}.\n")
        except KeyboardInterrupt:
            print("\nСеанс завершён.")
        finally:
            worker.close()


if __name__ == "__main__":
    main()
