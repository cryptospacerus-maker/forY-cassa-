from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import shlex
from tempfile import TemporaryDirectory
from threading import Event, Thread
from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import patch
from urllib.request import HTTPSHandler, build_opener
from uuid import uuid4

from coordinator.context import API_TRANSPORT, Blocked, digest, git
from coordinator.engine import base_files, make_commit, validate_files
from coordinator.runner import REVIEW, TEXT, schema
from coordinator_v2 import demo_fixture
from coordinator_v2.engine import PLAN, WORK
from coordinator_v2.runtime import DockerSandbox, Evidence, Project, docker
from .cli import Adapter, AuthError, CliError, validate
from .app_auth import REPO
from .contracts import plan_for_execution, role_contract, task_write_scope
from .engine import advance, delivery_state
from . import github
from .queue import Conflict, Queue, transaction
from .transport import Client, CoordinatorRateLimit, NoRedirect, server
from .worker import Worker

IMAGE = "sha256:" + "1" * 64
SCHEMA = schema({"answer": TEXT})
ROLES = {"tolya": "developer", "semen": "interface", "third": "analyst"}
EXTRA_PATH = "coordinator_v2/demo/app/extra.txt"


class Sandbox:
    image = IMAGE

    def __init__(self):
        self.calls = []

    def run(self, check, sha):
        self.calls.append((check.name, sha))
        bad = check.name == "qa-unit" and b'category == "unknown"' in git(
            "show", f"{sha}:coordinator_v2/demo/app/store.py")
        return Evidence(check.name, sha, "fail" if bad else "pass", int(bad), 0, "0" * 64,
                        ("Unknown category",) if bad else ())


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "queue.sqlite"
        self.time = 0
        self.queue = self.open_queue()
        self.spec = {"repo": "team/repo", "issue": 18, "actor": "owner", "request": "test",
                     "mode": "fixture", "base": git("rev-parse", "29fd98b").decode().strip(),
                     "image": IMAGE, "project": "lab", "features": ["tests", "browser"],
                     "snapshot": demo_fixture.SNAPSHOT}
        self.key = self.queue.submit(self.spec)

    def open_queue(self):
        return Queue(self.path, clock=lambda: self.time)

    def test_worker_auth_diagnostic_stays_local(self):
        self.queue.step(self.key, "analyst", 0, {"schema": SCHEMA, "mode": "fixture"})

        def adapter(*args):
            raise AuthError("exec", "refresh_reused")

        def client(action, payload):
            if action == "complete":
                self.assertEqual(payload["error"], "auth")
                self.assertNotIn("stage", payload)
                self.assertNotIn("reason", payload)
            return getattr(self.queue, action)(**payload)

        worker = Worker(client, self.root / "third", "third", "acct", "test", adapter)
        self.assertTrue(worker.once())
        with transaction(worker.path) as db:
            self.assertEqual(tuple(db.execute("SELECT stage,reason FROM auth_diagnostics").fetchone()),
                             ("exec", "refresh_reused"))

    def loopback_tls(self, http):
        if not shutil.which("openssl"):
            self.skipTest("OpenSSL is unavailable")
        cert, key = self.root / "cert.pem", self.root / "key.pem"
        config = self.root / "openssl.cnf"
        config.write_text("[req]\ndistinguished_name=dn\nx509_extensions=alt\nprompt=no\n"
                          "[dn]\nCN=localhost\n[alt]\nsubjectAltName=IP:127.0.0.1\n")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-config", config, "-keyout", key, "-out", cert],
                       capture_output=True, check=True, timeout=10)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        http.socket = tls.wrap_socket(http.socket, server_side=True)
        return ssl.create_default_context(cafile=cert)

    def test_restart_and_expiry_do_not_requeue_leased_job(self):
        row = self.queue.step(self.key, "analyst", 0, {})
        self.queue.register("third", "acct", "test")
        self.assertEqual(self.queue.status()["workers"]["tolya"]["status"], "offline")
        job = self.queue.claim("third", "acct")
        self.time = 46
        reopened = self.open_queue()
        self.assertEqual(reopened.submit(self.spec), self.key)
        self.assertEqual(reopened.status()["workers"]["third"]["status"], "uncertain")
        self.assertEqual(reopened.step(self.key, "analyst", 0, {})["status"], "needs_review")
        with self.assertRaisesRegex(Conflict, "lease_expired"):
            reopened.complete("third", "acct", row["id"], job["attempt"], answer={"answer": "late"})
        with self.assertRaisesRegex(Conflict, "unresolved_execution"):
            reopened.unpause("third")
        reopened.review(row["id"], "confirmed_stopped")
        reopened.unpause("third")
        self.assertIsNone(reopened.claim("third", "acct"))
        with self.assertRaisesRegex(Conflict, "request_changed"):
            reopened.submit(dict(self.spec, snapshot={"title": "changed"}))

    def test_concurrent_claim_and_quota_pause_only_assigned_worker(self):
        for role in ("analyst", "tester", "developer"):
            self.queue.step(self.key, role, 0, {})
        self.queue.register("third", "acct", "test")
        self.queue.register("tolya", "other", "test")
        with self.assertRaisesRegex(Conflict, "account_already_registered"):
            self.queue.register("semen", "acct", "test")
        with ThreadPoolExecutor(8) as pool:
            jobs = [job for job in pool.map(lambda _: self.queue.claim("third", "acct"), range(12)) if job]
        self.assertEqual(len(jobs), 1)
        job, = jobs
        self.queue.complete("third", "acct", job["id"], job["attempt"], error="quota")
        self.queue.complete("third", "acct", job["id"], job["attempt"], error="quota")
        self.assertIsNone(self.queue.claim("third", "acct"))
        self.assertEqual(self.queue.claim("tolya", "other")["role"], "developer")
        self.queue.unpause("third")
        self.assertEqual(self.queue.claim("third", "acct")["role"], "tester")

    def test_outbox_retry_uses_local_result_without_reinvoking(self):
        self.queue.step(self.key, "analyst", 0, {"schema": SCHEMA, "mode": "fixture"})
        executions = []

        def adapter(job, *args):
            executions.append(job["id"])
            return str(uuid4()), {"answer": "done"}, None

        def client(action, payload):
            worker, account = payload.pop("worker"), payload.pop("account")
            result = getattr(self.queue, action)(worker, account, **payload)
            if action == "complete":
                raise OSError("response lost after commit")
            return result

        path = self.root / "third"
        worker = Worker(client, path, "third", "acct", "test", adapter)
        with self.assertRaises(OSError):
            worker.once()

        def restored(action, payload):
            return getattr(self.queue, action)(**payload)

        restarted = Worker(restored, path, "third", "acct", "test", adapter)
        self.assertFalse(restarted.once())
        self.assertEqual(len(executions), 1)
        self.assertEqual(self.queue.status()["jobs"][0]["status"], "ok")
        with self.assertRaisesRegex(Conflict, "worker_state_identity_mismatch"):
            Worker(restored, path, "third", "changed", "test", adapter)

    @unittest.skipUnless(shutil.which("openssl"), "OpenSSL is unavailable")
    def test_https_429_retries_first_heartbeat_and_stored_completion(self):
        creds = {name: {"token": name * 16, "account": name + "-account"} for name in ROLES}
        self.queue.step(self.key, "analyst", 0, {"schema": SCHEMA, "mode": "fixture"})
        http = server(0, self.queue, creds)
        self.addCleanup(http.server_close)
        trust = self.loopback_tls(http)
        attempts = []
        remaining = {"heartbeat": 2, "complete": 1}

        class ThrottledHandler(http.RequestHandlerClass):
            def do_POST(self):
                action = self.path.rsplit("/", 1)[-1]
                attempts.append((self.client_address[0], action))
                if remaining.get(action, 0):
                    remaining[action] -= 1
                    self.send_error(429)
                    return
                super().do_POST()

        http.RequestHandlerClass = ThrottledHandler
        listener = Thread(target=http.serve_forever, daemon=True)
        listener.start()
        self.addCleanup(listener.join)
        self.addCleanup(http.shutdown)
        executions = []

        def adapter(job, *args):
            executions.append(job["id"])
            self.assertEqual(remaining["heartbeat"], 0)
            return str(uuid4()), {"answer": "done"}, None

        def client(name):
            result = Client(f"https://127.0.0.1:{http.server_port}", creds[name]["token"])
            result.opener = build_opener(NoRedirect(), HTTPSHandler(context=trust))
            return result

        other = client("semen")
        other("register", {"worker": "semen", "account": "semen-account", "version": "test"})
        worker = Worker(client("third"), self.root / "third",
                        "third", "third-account", "test", adapter)
        with patch("coordinator_v3.worker.time.sleep"):
            self.assertTrue(worker.once())
        self.assertEqual([action for _, action in attempts],
                         ["register", "register", "claim", "heartbeat", "heartbeat", "heartbeat",
                          "complete", "complete"])
        self.assertEqual({address for address, _ in attempts}, {"127.0.0.1"})
        self.assertEqual(len(executions), 1)
        self.assertEqual(self.queue.status()["jobs"][0]["status"], "ok")

    def test_rate_limited_first_heartbeat_stops_without_starting_adapter(self):
        self.queue.step(self.key, "analyst", 0, {"schema": SCHEMA, "mode": "fixture"})
        heartbeats = []

        def client(action, payload):
            if action == "heartbeat":
                heartbeats.append(action)
                raise CoordinatorRateLimit("coordinator_rate_limit")
            return getattr(self.queue, action)(**payload)

        worker = Worker(client, self.root / "third", "third", "acct", "test",
                        lambda *args: self.fail("Adapter started without an accepted heartbeat"))
        with patch("coordinator_v3.worker.time.sleep"):
            self.assertTrue(worker.once())
        self.assertEqual(len(heartbeats), 4)
        self.assertFalse((worker.root / "work" / "analyst" / self.key).exists())
        with transaction(self.path) as db:
            self.assertEqual(db.execute("SELECT status,error FROM jobs").fetchone()[:],
                             ("needs_review", "coordinator_rate_limit"))
        self.assertEqual(self.queue.status()["workers"]["third"]["status"], "ready")

    def test_first_heartbeat_does_not_retry_when_lease_budget_is_short(self):
        self.queue.lease = 12
        self.queue.step(self.key, "analyst", 0, {"schema": SCHEMA, "mode": "fixture"})
        attempts = []

        def client(action, payload):
            if action == "heartbeat":
                attempts.append(action)
                raise CoordinatorRateLimit("coordinator_rate_limit")
            return getattr(self.queue, action)(**payload)

        worker = Worker(client, self.root / "third", "third", "acct", "test",
                        lambda *args: self.fail("Adapter started without an accepted heartbeat"))
        with patch("coordinator_v3.worker.time.sleep") as sleep:
            self.assertTrue(worker.once())
        self.assertEqual(len(attempts), 1)
        sleep.assert_not_called()

    def test_https_full_cycle_with_three_workers_repair_and_exact_sha(self):
        image = os.environ.get("COORDINATOR_V2_TEST_IMAGE")
        if image:
            image = docker("image", "inspect", "--format", "{{.Id}}", image)
        self.full_cycle(image or IMAGE)

    def test_model_qa_fail_transfers_full_feedback_and_resumes_once(self):
        self.full_cycle(IMAGE, model_qa_fail=True)

    def test_browser_failure_stops_without_a_repair_or_tester_job(self):
        self.full_cycle(IMAGE, stop_on_failure=True)

    def test_unrecognized_browser_failure_output_is_kept_privately(self):
        sandbox = DockerSandbox.__new__(DockerSandbox)
        sandbox.image = IMAGE
        sandbox.failure_logs = self.root / "qa-logs"
        sha = self.spec["base"]
        check = Project.load(sha, "lab").for_role("tester", {"browser"})[0]
        raw = b"  1) Chromium failed to start\n  browserType.launch: Target closed\n"
        state = {"Status": "exited", "Error": "", "OOMKilled": False}
        with subprocess.Popen([sys.executable, "-c", f"import sys; sys.stderr.buffer.write({raw!r}); sys.exit(1)"],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
            with patch("coordinator_v2.runtime.docker", side_effect=["test-container", json.dumps(state)]), \
                    patch("coordinator_v2.runtime.subprocess.Popen", return_value=child), \
                    patch("coordinator_v2.runtime.subprocess.run"):
                evidence = sandbox._run(check, sha, self.root)
        self.assertEqual((evidence.status, evidence.exit_code, evidence.diagnostics), ("fail", 1, ()))
        self.assertNotIn("Chromium", json.dumps(evidence.data()))
        report, = sandbox.failure_logs.glob("*.log")
        self.assertEqual(report.stat().st_mode & 0o777, 0o600)
        header, payload = report.read_bytes().split(b"\n", 1)
        self.assertEqual(payload, raw)
        self.assertEqual(json.loads(header), {
            "sha": sha, "image": IMAGE, "check": "qa-browser", "status": "fail", "exit_code": 1,
            "captured_bytes": len(raw), "capture_complete": True, "docker_state": state,
        })

    def test_plan_repair_preserves_text_and_hard_bounds(self):
        base = self.spec["base"]
        project = Project.load(base, "lab")
        plan = demo_fixture.plan("dependency")
        for task in plan["tasks"]:
            task["mcp_category"] = ""
        boundary = "а" * 350
        self.assertEqual(plan_for_execution(dict(plan, criteria=[boundary]), project, set(), base)["criteria"],
                         [boundary])
        long = "а" * 336 + " " + "б" * 65
        original = dict(plan, criteria=[long])
        corrected = plan_for_execution(original, project, set(), base)
        self.assertEqual("".join(corrected["criteria"]), long)
        self.assertEqual(original["criteria"], [long])
        for criteria in (["а" * 351], [long] * 5, ["  "], []):
            with self.subTest(lengths=list(map(len, criteria))), self.assertRaises(Blocked):
                plan_for_execution(dict(plan, criteria=criteria), project, set(), base)
        self.assertEqual(plan_for_execution(dict(plan, blocker="Уточнить требования", criteria=[]),
                                           project, set(), base)["blocker"], "Уточнить требования")
        path = plan["tasks"][0]["paths"][0]
        with self.assertRaisesRegex(Blocked, "Родительский путь"):
            plan_for_execution(dict(plan, tasks=[dict(plan["tasks"][0], paths=[path + "/new.py"])]),
                               project, set(), base)
        with self.assertRaisesRegex(Blocked, "вложены"):
            plan_for_execution(dict(plan, tasks=[dict(plan["tasks"][0], paths=[path, path + "/new.py"])]),
                               project, set(), base)
        with self.assertRaises(Blocked):
            plan_for_execution(dict(plan, tasks=[dict(plan["tasks"][0], depends_on=["interface"])]),
                               project, set(), base)

    def test_role_contracts_enforce_choices_without_mutating_shared_schemas(self):
        _, plan_schema = role_contract("analyst", "", {"mcp_categories": {}}, PLAN)
        plan = demo_fixture.plan("dependency")
        for task in plan["tasks"]:
            task["mcp_category"] = ""
        validate(plan, plan_schema)
        for invalid in (dict(plan["tasks"][0], role="tester"), dict(plan["tasks"][0], mcp_category="office"),
                        dict(plan["tasks"][0], depends_on=["analyst"])):
            with self.assertRaises(CliError):
                validate(dict(plan, tasks=[invalid]), plan_schema)
        for role in ("developer", "interface"):
            _, work_schema = role_contract(role, "", {"allowed_paths": ["app.py"], "allowed_checks": ["unit"]}, WORK)
            valid = {"summary": "Изменён файл", "files": [{"path": "app.py", "content": "text"}], "check_ids": ["unit"]}
            validate(valid, work_schema)
            for invalid in (dict(valid, check_ids=["deploy"]),
                            dict(valid, files=[{"path": "outside.py", "content": "text"}]),
                            dict(valid, summary="\ud800")):
                with self.assertRaises(CliError):
                    validate(invalid, work_schema)
            instruction, work_schema = role_contract(role, "", {"allowed_paths": ["app.py"], "allowed_checks": []}, WORK)
            self.assertIn("Верни check_ids: []", instruction)
            self.assertEqual(work_schema["properties"]["check_ids"]["maxItems"], 0)
            validate(dict(valid, check_ids=[]), work_schema)
            with self.assertRaises(CliError):
                validate(valid, work_schema)
        sha = self.spec["base"]
        _, qa_schema = role_contract("tester", "", {"sha": sha}, REVIEW)
        validate({"sha": sha, "verdict": "fail", "findings": "Файл отличается"}, qa_schema)
        for invalid in ({"sha": "0" * 40, "verdict": "pass"}, {"sha": sha, "verdict": "accepted"}):
            with self.assertRaises(CliError):
                validate(dict(invalid, findings="Тест"), qa_schema)
        validate({"sha": "0" * 40, "verdict": "pass", "findings": ""}, REVIEW)

    def test_pilot_write_scope_is_scoped_to_repository_and_issue(self):
        spec = dict(self.spec, repo=REPO, issue=18)
        allowed = task_write_scope(spec)
        self.assertIsNotNone(allowed)
        self.assertEqual(task_write_scope(dict(spec, repo=REPO.upper())), allowed)
        plan = demo_fixture.plan("dependency")
        for task in plan["tasks"]:
            task["mcp_category"] = ""
        args = (Project.load(spec["base"], "lab"), set(), spec["base"])
        self.assertEqual(plan_for_execution(plan, *args, allowed), plan)
        plan["tasks"][0]["paths"].append(EXTRA_PATH)
        _, contract = role_contract("analyst", "", {"mcp_categories": {}, "allowed_paths": allowed}, PLAN)
        with self.assertRaises(CliError):
            validate(plan, contract)
        with self.assertRaisesRegex(Blocked, "список файлов задачи"):
            plan_for_execution(plan, *args, allowed)
        for future in (dict(spec, issue=19), dict(spec, repo="other/repo")):
            self.assertIsNone(task_write_scope(future))
            self.assertEqual(plan_for_execution(plan, *args, task_write_scope(future)), plan)

    def test_server_rejects_pilot_work_answer_outside_scope(self):
        self.queue.finish(self.key, {"status": "cancelled"})
        spec = dict(self.spec, repo=REPO)
        key = self.queue.submit(spec)
        sandbox = Sandbox()

        def tick():
            advance(self.queue, self.root, lambda _: spec["snapshot"], lambda *_: sandbox)

        tick()
        self.queue.register("third", "analyst-acct", "test")
        analyst = self.queue.claim("third", "analyst-acct")
        plan = demo_fixture.plan("dependency")
        for task in plan["tasks"]:
            task["mcp_category"] = ""
        self.queue.complete("third", "analyst-acct", analyst["id"], analyst["attempt"], answer=plan)
        tick()
        self.queue.register("tolya", "developer-acct", "test")
        developer = self.queue.claim("tolya", "developer-acct")
        # Bypass the Worker-side JSON check; the coordinator still validates the stored answer.
        self.queue.complete("tolya", "developer-acct", developer["id"], developer["attempt"], answer={
            "summary": "Проверка области записи", "files": [{"path": EXTRA_PATH, "content": "unused"}],
            "check_ids": [],
        })
        tick()
        with transaction(self.path) as db:
            status, result = db.execute("SELECT status,result FROM runs WHERE id=?", (key,)).fetchone()
            self.assertEqual(status, "blocked")
            self.assertIn("не соответствует схеме", json.loads(result)["reason"])
            self.assertEqual(db.execute("SELECT count(*) FROM jobs WHERE run=?", (key,)).fetchone()[0], 2)
        self.assertFalse(sandbox.calls)

    def test_work_file_byte_limit_and_write_scope(self):
        paths = ["app.py"]
        boundary = "я" * 6000
        entry = {"path": paths[0], "content": boundary}
        self.assertEqual(validate_files({"summary": "т" * 2000, "files": [entry]}, paths),
                         {paths[0]: boundary})
        for files in ([dict(entry, content=boundary + " ")], [dict(entry, content="\0")],
                      [entry, entry], [dict(entry, path="other.py")], []):
            with self.assertRaises(Blocked):
                validate_files({"summary": "ok", "files": files}, paths)
        with self.assertRaises(Blocked):
            validate_files({"summary": "т" * 2001, "files": [entry]}, paths)

    def test_missing_qa_blocks_before_queuing_the_analyst(self):
        self.queue.finish(self.key, {"status": "cancelled"})
        key = self.queue.submit(dict(self.spec, request="missing-qa", features=["execution"]))
        advance(self.queue, self.root, lambda spec: spec["snapshot"],
                lambda *_: self.fail("Sandbox started without a trusted QA profile"))
        with transaction(self.path) as db:
            status, result = db.execute("SELECT status,result FROM runs WHERE id=?", (key,)).fetchone()
            self.assertEqual(status, "blocked")
            self.assertIn("проверки QA", json.loads(result)["reason"])
            self.assertFalse(db.execute("SELECT 1 FROM jobs WHERE run=?", (key,)).fetchone())

    def full_cycle(self, image, *, model_qa_fail=False, stop_on_failure=False):
        creds = {name: {"token": name * 16, "account": name + "-account"} for name in ROLES}
        http = server(0, self.queue, creds)
        self.addCleanup(http.server_close)
        trust = self.loopback_tls(http)
        listener = Thread(target=http.serve_forever, daemon=True)
        listener.start()
        try:
            url = f"https://127.0.0.1:{http.server_port}"

            def client(token):
                instance = Client(url, token)
                instance.opener = build_opener(NoRedirect(), HTTPSHandler(context=trust))
                return instance

            other = client(creds["tolya"]["token"])
            with self.assertRaisesRegex(Conflict, "worker_request_rejected"):
                other("register", {"worker": "third", "account": creds["third"]["account"], "version": "test"})
            calls = []
            executable = self.root / "fake-codex"
            executable.write_text("#!/bin/sh\nexec " + shlex.quote(sys.executable) + " "
                                  + shlex.quote(str(self.root / "fake_agent.py")) + ' "$@"\n')
            executable.chmod(0o700)
            (self.root / "fake_agent.py").write_text("""
import json, sys
from pathlib import Path
args = sys.argv[1:]
if args == ["login", "status"]:
    print("Logged in using ChatGPT")
    raise SystemExit(0)
assert args[0] == "exec" and "--ignore-user-config" in args and "--ignore-rules" in args
assert args[args.index("--sandbox") + 1] == "read-only"
assert "\\nКонтекст: " in sys.stdin.read()
reply = json.loads(Path("stub.json").read_text())
assert ("resume" in args) == reply["resume"]
if reply["resume"]:
    assert args[-2] == reply["thread"]
answer = json.dumps(reply["answer"])
Path(args[args.index("-o") + 1]).write_text(answer)
print(json.dumps({"type": "thread.started", "thread_id": reply["thread"]}))
print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": answer}}))
print(json.dumps({"type": "turn.completed", "usage": reply["usage"]}))
""")
            repo, issue, base = REPO.lower(), 18, self.spec["base"]
            store = self.root / "store.git"
            subprocess.run(["git", "clone", "--quiet", "--bare", "--no-local", ".", str(store)],
                           cwd=Path(__file__).resolve().parents[1], check=True)
            subprocess.run(["git", "--git-dir", str(store), "remote", "set-url", "origin",
                            f"https://github.com/{repo}.git"], check=True)
            git_store = patch.dict(os.environ, COORDINATOR_V3_GIT_STORE=str(store))
            git_store.start()
            self.addCleanup(git_store.stop)
            requirement = "Issue 18: фильтр по категории, пустое состояние и сброс. Связано с #15.\n"
            current_requirement = "QA проверяет Python и браузер на одном SHA. " * 80 + "КОНЕЦ"
            linked_comment = "Условия связанных требований " * 232 + "ЗАВЕРШЕНИЕ"
            historical_shape = "а" * 336 + " " + "б" * 65
            full_feedback = "Проверь фактический результат. " * 24 + "Условие после 450-го символа."
            old_report = "Попытка допуска остановлена: старое окно закрыто. " * 50
            expired = "Разовое условие седьмого №18: 30 ноября 22:05–22:22 МСК, Тёма — купленные кредиты."
            owner = {"type": "User", "login": "owner"}
            bot = {"type": "Bot", "login": "publisher[bot]", "id": 42}
            command = {"id": 7264412638, "user": owner, "body": "/coordinator-v3 new-window",
                       "issue_url": f"https://api.github.com/repos/{REPO}/issues/18"}
            comments = [
                {"id": 7263569906, "user": owner, "body": old_report},
                {"id": 7288684610, "user": owner, "body": expired},
                {"id": 100, "user": owner, "body": current_requirement},
                command,
            ]
            reports = []
            issue_body = {"title": "Контрольная задача №18", "state": "open",
                          "body": requirement + "<!-- coordinator-v3:history-comment:7263569906 -->\n"
                          "<!-- coordinator-v3:requirement-comment:100 -->"}

            def transport(path, *, method, data, paginate):
                self.assertTrue(path.startswith(f"repos/{repo}/"))
                route = path.removeprefix(f"repos/{repo}/")
                if method == "POST" and route == "issues/18/comments":
                    report = {"user": bot, "body": data["body"], "html_url": "https://example.test/report"}
                    comments.append(report)
                    reports.append(report)
                    return report
                return {
                    "issues/18": issue_body,
                    "issues/18/comments?per_page=100": [comments],
                    "issues/15": {"title": "Связанные требования", "state": "closed", "body": "Контекст проекта.\n"
                                  "<!-- coordinator-v3:requirement-comment:101 -->"},
                    "issues/15/comments?per_page=100": [[{"id": 101, "user": owner, "body": linked_comment}]],
                    f"issues/comments/{command['id']}": command,
                    "collaborators/owner/permission": {"permission": "write"},
                    "git/ref/heads/main": {"object": {"sha": base}},
                }[route]

            self.addCleanup(API_TRANSPORT.reset, API_TRANSPORT.set(transport))
            actors = patch.dict(os.environ, COORDINATOR_ACTORS="owner")
            actors.start()
            self.addCleanup(actors.stop)
            self.queue.finish(self.key, {"status": "cancelled"})
            features = ["tests", "browser", "execution"]
            with patch.dict(issue_body, body=requirement * 1500):
                with self.assertRaisesRegex(Blocked, "Весь контекст Issue"):
                    github.ingest(self.queue, repo, issue, command["id"], "lab", features, image)
            repair_options = {} if stop_on_failure else {"allow_repair": True}
            self.key = github.ingest(self.queue, repo, issue, command["id"], "lab", features, image, **repair_options)
            with transaction(self.path) as db:
                self.spec = json.loads(db.execute("SELECT spec FROM runs WHERE id=?", (self.key,)).fetchone()["spec"])
            snapshot = self.spec["snapshot"]
            legacy = github.current({**self.spec, "explicit_requirement_comments": False})
            self.assertIn(expired, [item["body"] for item in legacy["comments"]])
            self.assertNotIn(expired, json.dumps(snapshot, ensure_ascii=False))
            with patch.dict(comments[1], body=expired + " Историческая пометка."):
                self.assertEqual(github.current(self.spec), snapshot)
            with patch.dict(comments[2], body=current_requirement + " Новое требование."):
                self.assertNotEqual(digest(github.current(self.spec)), digest(snapshot))
            with patch.dict(issue_body, body=issue_body["body"] + "\n<!-- coordinator-v3:requirement-comment:999 -->"):
                with self.assertRaisesRegex(Blocked, "комментарий с требованиями отсутствует"):
                    github.current(self.spec)
            self.assertEqual(snapshot["comments"], [{"author": "owner", "body": current_requirement}])
            self.assertEqual(snapshot["linked"][0]["comments"], [{"author": "owner", "body": linked_comment}])

            def fake(job, work, home, previous, cancelled):
                role = job["role"]
                payload = json.loads(job["prompt"].rsplit("\nКонтекст: ", 1)[1])
                self.assertEqual(payload["requirements"]["body"], requirement)
                self.assertEqual(payload["requirements_sha256"], digest(snapshot))
                self.assertEqual(payload["base_sha"], self.spec["base"])
                self.assertNotIn("22:05–22:22", job["prompt"])
                self.assertIn("поручение и схема этой роли имеют приоритет", job["prompt"])
                self.assertIn("Ветки, запись файлов, запуск команд и проверок выполняет координатор", job["prompt"])
                if role in {"developer", "interface"}:
                    self.assertTrue(payload["criteria"] and payload["allowed_paths"] and payload["files"])
                    self.assertEqual(payload["criteria"][-1], historical_shape)
                    fields = job["schema"]["properties"]
                    self.assertEqual(fields["files"]["items"]["properties"]["path"]["enum"], payload["allowed_paths"])
                    self.assertEqual(fields["check_ids"]["items"]["enum"], payload["allowed_checks"])
                    if model_qa_fail and previous:
                        self.assertEqual(payload["feedback"], [full_feedback])
                if role == "interface":
                    self.assertIn("developer", payload["dependencies"])
                if role == "analyst":
                    allowed = list(task_write_scope(self.spec))
                    self.assertEqual(payload["allowed_paths"], allowed)
                    self.assertLessEqual(set(payload["candidate_paths"]), set(allowed))
                    self.assertEqual(job["schema"]["properties"]["tasks"]["items"]["properties"]["paths"]["items"]["enum"],
                                     allowed)
                    prelude = job["prompt"].splitlines()[0]
                    self.assertIn("допуск GitHub для текущего запуска подтверждён", prelude)
                    admission = json.loads(prelude[prelude.index("{"):])
                    self.assertEqual(admission["run"], job["run"])
                    self.assertEqual(admission["requirements_sha256"], digest(snapshot))
                    self.assertLessEqual(admission["checked_at_unix"], self.time)
                    self.assertGreater(admission["valid_until_unix"], self.time)
                    self.assertNotIn("старое окно закрыто", job["prompt"])
                    self.assertNotIn("coordinator-v3:history-comment", job["prompt"])
                    self.assertIn(current_requirement, job["prompt"])
                    instruction = job["prompt"].rsplit("\nПоручение: ", 1)[1].splitlines()[0]
                    self.assertIn("включай только нужные для задачи рабочие роли", instruction)
                    self.assertIn("developer (Тёма) и interface (Ксю)", instruction)
                    self.assertIn("Проверки опиши в criteria", instruction)
                    self.assertIn("QA назначает координатор", instruction)
                    self.assertIn("роль tester (Андрюха) в tasks не добавляй", instruction)
                    self.assertIn("Создавать другие файлы нельзя", instruction)
                    answer = demo_fixture.plan("dependency")
                    answer["criteria"] += ["Сверить фильтр.", "Сверить сброс.", historical_shape]
                    for task in answer["tasks"]:
                        task["mcp_category"] = ""
                else:
                    answer = demo_fixture.model(role, "", payload, job["schema"])["answer"]
                    if role == "tester":
                        self.assertEqual(payload["criteria"][-1], historical_shape)
                        self.assertEqual(job["schema"]["properties"]["sha"]["enum"], [payload["sha"]])
                        self.assertEqual(payload["qa_image"], image)
                        with transaction(self.path) as db:
                            stored = [Evidence(**json.loads(row[0])).data() for row in db.execute(
                                "SELECT evidence FROM checks WHERE run=? AND sha=? "
                                "AND name IN ('qa-unit', 'qa-browser')", (self.key, payload["sha"]))]
                        self.assertEqual({item["check"] for item in payload["qa_evidence"]}, {"qa-unit", "qa-browser"})
                        self.assertCountEqual(payload["qa_evidence"], stored)
                        self.assertTrue(all(item["sha"] == payload["sha"] and item["status"] == "pass"
                                            and item["exit_code"] == 0 for item in payload["qa_evidence"]))
                        if model_qa_fail and not previous:
                            answer.update(verdict="fail", findings=full_feedback)
                    elif model_qa_fail and not previous and role == "developer":
                        answer = demo_fixture.model(role, "", {**payload, "feedback": ["fixture"]}, job["schema"])["answer"]
                    if role in {"developer", "interface"}:
                        answer["check_ids"] *= 2
                thread = previous or str(uuid4())
                usage = {"input_tokens": 2} if role == "developer" else None
                calls.append((role, work, home, previous, thread))
                stub = work / "stub.json"
                stub.write_text(json.dumps({"thread": thread, "answer": answer, "resume": bool(previous), "usage": usage}))
                try:
                    return Adapter(executable)(job, work, home, previous, cancelled)
                finally:
                    stub.unlink()

            workers = [
                Worker(client(cred["token"]), self.root / name, name, cred["account"], "fake CLI",
                       fake, mode="github")
                for name, cred in creds.items()
            ]
            sandbox = Sandbox() if image == IMAGE else None
            if stop_on_failure:
                def browser_failure(check, sha):
                    passed = check.name != "qa-browser"
                    return Evidence(check.name, sha, "pass" if passed else "fail", int(not passed),
                                    0, "0" * 64)
                sandbox.run = browser_failure
            for _ in range(12):
                advance(self.open_queue(), self.root, github.current,
                        (lambda *_: sandbox) if sandbox else DockerSandbox)
                for worker in workers:
                    worker.once()
                if all(run["status"] != "pending" for run in self.queue.status()["runs"]):
                    break
            with transaction(self.path) as db:
                result = json.loads(db.execute("SELECT result FROM runs WHERE id=?", (self.key,)).fetchone()[0])
            if stop_on_failure:
                self.assertEqual(result["status"], "failed", result)
                self.assertEqual([call[0] for call in calls], ["analyst", "developer", "interface"])
                self.assertEqual(len(result["checks"]), 1)
                self.assertEqual([(item["check"], item["status"]) for item in result["checks"][0]["evidence"]],
                                 [("qa-unit", "pass"), ("qa-browser", "fail")])
                with transaction(self.path) as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM jobs WHERE run=?", (self.key,)).fetchone()[0], 3)
                self.assertEqual(git("rev-parse", f"refs/coordinator-v3-failures/{self.key}").decode().strip(),
                                 result["sha"])
                self.assertNotIn("repair.requested", (self.root / f"{self.key}.jsonl").read_text())
                with self.assertRaises(Blocked):
                    delivery_state(self.spec, self.key, result)
                self.assertFalse(reports)
                return
            self.assertEqual(result["status"], "passed", result)
            self.assertEqual([check["verdict"] for check in result["checks"]], ["fail", "pass"])
            self.assertEqual("".join(result["criteria"][-2:]), historical_shape)
            self.assertEqual(delivery_state(self.spec, self.key, result), result["sha"])
            bare = self.root / "publisher.git"
            subprocess.run(["git", "init", "--bare", "--quiet", str(bare)], check=True)

            def git_call(*args):
                return git(*(str(bare) if item == "origin" else item for item in args))

            if not model_qa_fail:
                project = Project.load(base, "lab")
                changes = {**base_files(result["sha"], task_write_scope(self.spec)), EXTRA_PATH: "unassigned\n"}
                outside = make_commit(base, changes, self.key, result["round"])
                qa = sandbox or DockerSandbox(image, project, base)
                evidence = [qa.run(check, outside).data() for check in project.for_role("tester", set(features))]
                self.assertEqual([item["status"] for item in evidence], ["pass", "pass"])
                unsafe = dict(result, sha=outside, checks=[{"sha": outside, "verdict": "pass", "evidence": evidence}])
                with transaction(self.path) as db:
                    db.execute("UPDATE runs SET result=? WHERE id=?", (json.dumps(unsafe), self.key))
                with self.assertRaisesRegex(Blocked, "список файлов задачи"):
                    github.publish(self.queue, self.key, lambda user: user == bot,
                                   git_call=lambda *_: self.fail("Git remote called for out-of-scope result"))
                self.assertFalse(reports)
                self.assertFalse(git_call("ls-remote", "--refs", "origin"))
                with transaction(self.path) as db:
                    self.assertIsNone(db.execute("SELECT published FROM runs WHERE id=?", (self.key,)).fetchone()[0])
                    db.execute("UPDATE runs SET result=? WHERE id=?", (json.dumps(result), self.key))

            with patch.dict(issue_body, body="Изменённые требования."):
                with self.assertRaisesRegex(Blocked, "Требования изменились до публикации"):
                    github.publish(self.queue, self.key, lambda user: user == bot, git_call=git_call)
            self.assertFalse(git_call("ls-remote", "--refs", "origin"))
            for _ in range(2):
                self.assertEqual(github.publish(self.queue, self.key, lambda user: user == bot, git_call=git_call),
                                 "https://example.test/report")
            self.assertEqual(len(reports), 1)
            self.assertIn(result["sha"], reports[0]["body"])
            self.assertIn("@owner", reports[0]["body"])
            self.assertEqual(git_call("ls-remote", "--refs", "origin",
                                     f"refs/heads/coordinator/v3-result-18-{self.key}").decode().split()[0],
                             result["sha"])
            self.assertEqual(comments[0]["body"], old_report)
            self.assertIsNone(result["usage"]["total"])
            samples = result["usage"]["samples"]
            self.assertTrue(any(item["usage"] is None for item in samples))
            self.assertTrue(any(item["resume"] and item["usage"] == {"input_tokens": 2} for item in samples))
            rejected = dict(result, checks=[dict(result["checks"][-1], evidence=[])])
            with self.assertRaises(Blocked):
                delivery_state(self.spec, self.key, rejected)
            qa = result["checks"][-1]
            for bad_evidence in (
                [dict(qa["evidence"][0], sha=base), qa["evidence"][1]],
                [dict(qa["evidence"][0], exit_code=1), qa["evidence"][1]],
            ):
                with self.assertRaises(Blocked):
                    delivery_state(self.spec, self.key, dict(result, checks=[dict(qa, evidence=bad_evidence)]))
            with self.assertRaisesRegex(Blocked, "Нет положительного вердикта"):
                delivery_state(self.spec, self.key, dict(result, checks=[dict(qa, verdict="blocked")]))
            if sandbox:
                self.assertEqual(len(set(sandbox.calls)), len(sandbox.calls))

            analyst, developer, interface, *remaining = calls
            if model_qa_fail:
                first_review, repair, dependent, tester = remaining
                self.assertEqual(first_review[0], "tester")
                self.assertEqual(first_review[4], tester[3])
            else:
                repair, dependent, tester = remaining
                self.assertIsNone(tester[3])
            self.assertEqual([call[0] for call in (analyst, developer, interface, repair, dependent, tester)],
                             ["analyst", "developer", "interface", "developer", "interface", "tester"])
            self.assertNotEqual(analyst[1], tester[1])
            self.assertNotEqual(analyst[2], tester[2])
            self.assertNotEqual(analyst[4], tester[4])
            self.assertEqual(developer[4], repair[3])
            self.assertEqual(interface[4], dependent[3])
            self.assertEqual(repair[1], developer[1])
            journal = (self.root / f"{self.key}.jsonl").read_text()
            self.assertNotIn(analyst[4], journal)
            self.assertIn("plan.criteria_normalized", journal)
            self.assertIn("qa.finished", journal)
        finally:
            http.shutdown()
            listener.join()

    def test_changed_requirements_cancel_pending_steps(self):
        sandbox = Sandbox()
        advance(self.queue, self.root, lambda spec: spec["snapshot"], lambda *_: sandbox)
        advance(self.queue, self.root, lambda spec: {"title": "changed"}, lambda *_: sandbox)
        self.queue.register("third", "acct", "test")
        self.assertIsNone(self.queue.claim("third", "acct"))
        self.assertEqual(self.queue.status()["runs"][0]["status"], "blocked")

    def test_ingest_uses_only_admitted_issue_comment_and_deduplicates(self):
        event = {"user": {"type": "User", "login": "Owner"}, "body": "/coordinator-v3 same",
                 "issue_url": "https://api.github.com/repos/Team/RePo/issues/18"}

        def fetch(repo, route):
            return event if route.startswith("issues/comments/") else {"object": {"sha": self.spec["base"]}}

        kwargs = {"project": "lab", "features": ["tests"], "image": IMAGE}
        with patch.object(github, "api", side_effect=fetch), patch.object(github, "check_author") as admit, patch.object(
                github, "issue_data", return_value=demo_fixture.SNAPSHOT) as data:
            with self.assertRaises(Blocked):
                github.ingest(self.queue, "team/repo", 99, 123, **kwargs)
            admit.assert_not_called()
            key = github.ingest(self.queue, "team/repo", 18, 123, **kwargs)
            self.assertEqual(github.ingest(self.open_queue(), "team/repo", 18, 123, **kwargs), key)
            self.assertEqual(data.call_count, 1)
            admit.assert_called_with("team/repo", "owner")

            with transaction(self.path) as db:
                spec = json.loads(db.execute("SELECT spec FROM runs WHERE id = ?", (key,)).fetchone()["spec"])
            self.assertEqual(spec["repo"], "team/repo")
            with patch.object(github, "verify_main"):
                self.assertEqual(github.current(spec), demo_fixture.SNAPSHOT)
                for url in (
                    "https://api.github.com/repos/Team/RePo/issues/19",
                    "https://api.github.com/repos/Other/RePo/issues/18",
                    "https://api.github.com/repos/Team/Other/issues/18",
                    "https://api.github.com.example/repos/Team/RePo/issues/18",
                    "http://api.github.com/repos/Team/RePo/issues/18",
                    "https://api.github.com/repos/Team/RePo/issues/18?extra=1",
                ):
                    with self.subTest(url=url):
                        event["issue_url"] = url
                        with self.assertRaises(Blocked):
                            github.ingest(self.open_queue(), "team/repo", 18, 123, **kwargs)
                        with self.assertRaises(Blocked):
                            github.current(spec)

    def test_expiry_after_worker_stops_heartbeats_fences_result(self):
        self.queue.step(self.key, "analyst", 0, {})
        self.queue.register("third", "acct", "test")
        job = self.queue.claim("third", "acct")
        lease = (job["id"], job["attempt"])
        self.time = 40
        self.queue.heartbeat("third", "acct", *lease)
        self.time = 55
        self.assertEqual(self.open_queue().status()["jobs"][0]["status"], "leased")
        self.time = 86
        self.assertEqual(self.open_queue().status()["jobs"][0]["status"], "needs_review")
        with self.assertRaisesRegex(Conflict, "lease_expired"):
            self.queue.heartbeat("third", "acct", *lease)

    def test_publication_recovers_lost_reply_without_second_comment(self):
        with transaction(self.path) as db:
            spec = dict(self.spec, mode="github")
            db.execute("UPDATE runs SET status='blocked',spec=?,result=?",
                       (json.dumps(spec), json.dumps({"status": "blocked", "checks": []})))
        from .app_auth import Installation, PROFILES

        credential = Installation(PROFILES["publisher"], 123, 500, "ghs_mock.jwt.sig")
        bot = {"id": 123, "type": "Bot", "login": credential.profile.login}
        marker = f"<!-- coordinator-v3:report:{self.key} -->"
        posted = [{"body": marker, "html_url": "https://example.test/spoof", "user": dict(bot, id=456)}]

        def add(meta, body):
            posted.append({"body": body, "html_url": "https://example.test/comment", "user": bot})
            raise Blocked("connection lost")

        with patch.object(github, "comments", side_effect=lambda *_: posted), patch.object(
                github, "check_author"), patch.object(github, "add_comment", side_effect=add):
            with self.assertRaisesRegex(Blocked, "connection lost"):
                github.publish(self.queue, self.key, credential.matches)
            self.assertEqual(github.publish(self.open_queue(), self.key, credential.matches), posted[1]["html_url"])
            self.assertEqual(github.publish(self.open_queue(), self.key, credential.matches), posted[1]["html_url"])
        self.assertEqual(len(posted), 2)


class CliTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.binary = self.root / "codex"
        self.thread = str(uuid4())
        script = self.root / "fixture python.py"
        self.binary.write_text("#!/bin/sh\nexec " + shlex.quote(sys.executable) + " "
                               + shlex.quote(str(script)) + ' "$@"\n')
        script.write_text("""
import json, os, sys, time
from pathlib import Path
args = sys.argv[1:]
assert 'OPENAI_API_KEY' not in os.environ and 'GH_TOKEN' not in os.environ
if args[:2] == ['login', 'status']:
    print('Logged in using ChatGPT')
    sys.exit()
prompt = sys.stdin.read()
if prompt == 'quota':
    print(json.dumps({'type': 'turn.failed', 'error': {'message': 'Usage limit reached'}}))
    sys.exit(2)
if prompt == 'auth':
    print('Unauthorized', file=sys.stderr)
    sys.exit(1)
if prompt == 'timeout':
    time.sleep(10)
if prompt == 'overflow':
    print('x' * 900000)
assert args[:2] == ['exec', '--ignore-user-config']
assert args[args.index('--sandbox') + 1] == 'read-only'
assert args[-1] == '-'
thread = """ + repr(self.thread) + """
if 'resume' in args and prompt != 'mismatch':
    assert args[-2] == thread
if prompt == 'mismatch':
    thread = 'c7065185-e44e-41bf-a813-c30b33b2fed7'
answer = {'answer': prompt}
Path(args[args.index('-o')+1]).write_text(json.dumps(answer if prompt != 'invalid' else {}))
print('failed to load models cache: missing field supports_parallel_tool_calls', file=sys.stderr)
print(json.dumps({'type': 'thread.started', 'thread_id': thread}))
print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': json.dumps(answer)}}))
print(json.dumps({'type': 'turn.completed', 'usage': (
    {'input_tokens': 8, 'cached_input_tokens': 0, 'internal': 12} if prompt == 'resume' else None)}))
""")
        self.binary.chmod(0o700)

    def call(self, prompt, previous=None, timeout=2):
        return Adapter(self.binary, timeout)({"prompt": prompt, "schema": SCHEMA}, self.root,
                                            self.root / "codex-home", previous, Event())

    def test_poc_format_environment_and_explicit_resume(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test", "GH_TOKEN": "test"}):
            self.assertEqual(self.call("create"), (self.thread, {"answer": "create"}, None))
            self.assertEqual(self.call("resume", self.thread), (self.thread, {"answer": "resume"}, {"input_tokens": 8, "cached_input_tokens": 0}))

    def test_classifies_failures_and_bounds_output(self):
        for prompt, error in (("quota", "quota"), ("auth", "auth"), ("invalid", "invalid_output"),
                              ("overflow", "invalid_output"), ("mismatch", "wrong_session")):
            with self.subTest(prompt=prompt), self.assertRaisesRegex(CliError, error):
                self.call(prompt, self.thread)
        with self.assertRaisesRegex(CliError, "timeout"):
            self.call("timeout", timeout=.35)
        self.binary.unlink()
        with self.assertRaisesRegex(CliError, "unavailable"):
            self.call("create")

    def test_auth_failure_reports_only_allowlisted_stage_and_reason(self):
        with self.assertRaisesRegex(AuthError, "^auth$") as failed:
            self.call("auth")
        self.assertEqual((failed.exception.stage, failed.exception.reason), ("exec", "unspecified"))
        with patch("coordinator_v3.cli.run_bounded", return_value=(1, b"", b"refresh_token_reused SECRET")) as child:
            with self.assertRaisesRegex(AuthError, "^auth$") as failed:
                self.call("create")
        self.assertEqual((failed.exception.stage, failed.exception.reason), ("login_status", "refresh_reused"))
        child.assert_called_once()
        with patch("coordinator_v3.cli.run_bounded", side_effect=[
            (0, b"Logged in using ChatGPT", b""),
            (1, b"", b"refresh_token_expired SECRET"),
        ]):
            with self.assertRaisesRegex(AuthError, "^auth$") as failed:
                self.call("create")
        self.assertEqual((failed.exception.stage, failed.exception.reason), ("exec", "refresh_expired"))
        self.assertNotIn("SECRET", repr(failed.exception))


class RoleAcceptanceTest(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location(
            "role_acceptance", Path(__file__).resolve().parents[1] / "tools/coordinator-v3-ops/acceptance.py"
        )
        self.acceptance = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.acceptance)
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()

    def worker(self, path, name, role, outcome, delivered):
        worker = Worker(None, self.home / path, name, f"{name}-owner", "0.172.0", None)
        for parent in ("codex", "work"):
            (worker.root / parent / role).mkdir(parents=True)
        with transaction(worker.path) as db:
            state = "ok" if "answer" in outcome else "needs_review"
            db.execute("INSERT INTO turns VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
                "job", self.acceptance.RUN, role, "attempt", state, "private-thread", json.dumps(outcome), delivered,
            ))
        return worker.root

    def test_inspect_default_layout_filters_actual_auth_interval(self):
        root = self.worker(".local/state/coordinator-v3/semen", "semen", "interface", {"error": "auth"}, 1)
        logs = root / "codex/interface/log"
        logs.mkdir()
        (logs / "codex.log").write_text(
            "2026-11-30T11:25:41.999Z HTTP status 401 PRIVATE-LOG\n"
            "2026-11-30T14:25:56.234+03:00 refresh_token_expired PRIVATE-LOG\n"
            "2026-11-30T11:26:02.001Z HTTP status 403 PRIVATE-LOG\n"
            "2026-11-30T11:29:01Z refresh_token_reused PRIVATE-LOG\n"
            "2026-11-30T11:25:98Z refresh_token_invalidated PRIVATE-LOG\n"
        )
        with patch.object(Path, "home", return_value=self.home), redirect_stdout(io.StringIO()) as output:
            self.acceptance.inspect(self.acceptance.state_root("interface", None), "interface")
        rows = list(map(json.loads, output.getvalue().splitlines()))
        self.assertEqual(rows, [
            {"role": "interface", "state": "needs_review", "has_answer": False, "auth": True, "delivered": True},
            {"role": "interface", "records": 1, "time_matched_log_hints": ["refresh_expired"]},
        ])
        self.assertNotIn("PRIVATE-LOG", output.getvalue())
        self.assertNotIn("private-thread", output.getvalue())

    def test_tolyas_layout_uses_existing_profile_without_reusing_attempt(self):
        root = self.worker("worker-private/tolya/state", "tolya", "developer", {"answer": "private-answer"}, 0)
        output = subprocess.check_output([
            sys.executable, self.acceptance.__file__, "inspect", "--role", "developer", "--state-root", str(root),
        ], text=True, timeout=5)
        self.assertEqual(json.loads(output.splitlines()[0]), {
            "role": "developer", "state": "ok", "has_answer": True, "auth": False, "delivered": False,
        })
        self.assertNotIn("private-answer", output)
        expected, _ = self.acceptance.fixture("developer")
        with patch.object(self.acceptance, "cli_preflight", return_value="verified"), \
                patch.object(self.acceptance, "Adapter") as adapter, redirect_stdout(io.StringIO()):
            turn = adapter.return_value
            turn.return_value = ("private-thread", expected, None)
            self.acceptance.probe(root, "developer", "codex", "package-1")
            with self.assertRaises(FileExistsError):
                self.acceptance.probe(root, "developer", "codex", "package-1")
        turn.assert_called_once()
        _, temporary, profile, previous, _ = turn.call_args.args
        self.assertEqual(profile, root / "codex/developer")
        self.assertEqual(temporary.parent, root / "work/developer")
        self.assertFalse(temporary.exists())
        self.assertIsNone(previous)

    def test_state_root_rejects_wrong_binding_unowned_and_nonprivate_paths(self):
        root = self.worker("worker-private/tolya/state", "tolya", "developer", {"answer": {}}, 0)
        with patch.object(self.acceptance, "cli_preflight") as preflight:
            with self.assertRaisesRegex(ValueError, "Worker and account"):
                self.acceptance.probe(root, "interface", "codex", "package-1")
            with transaction(root / "worker.sqlite") as db:
                db.execute("UPDATE identity SET account='wrong-owner'")
            with self.assertRaisesRegex(ValueError, "Worker and account"):
                self.acceptance.probe(root, "developer", "codex", "package-1")
        preflight.assert_not_called()
        with patch.object(self.acceptance.os, "getuid", return_value=os.getuid() + 1):
            with self.assertRaisesRegex(ValueError, "owned and controlled"):
                self.acceptance.state_root("developer", root)
        root.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "owned and controlled"):
            self.acceptance.state_root("developer", root)
        root.chmod(0o700)
        alias = root.parent / "alias"
        alias.symlink_to(root)
        with self.assertRaisesRegex(ValueError, "owned and controlled"):
            self.acceptance.state_root("developer", alias)
