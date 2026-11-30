from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from coordinator.context import API_TRANSPORT, Blocked, git
from coordinator_v2 import demo_fixture
from . import autonomy
from .app_auth import PROFILES, REPO
from .engine import Deferred, advance
from .queue import Conflict, Queue, transaction
from .test_v3 import IMAGE, Sandbox
from .worker import Worker


class AutonomyTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "queue.sqlite"
        self.now = 100.0
        self.queue = Queue(self.path, clock=lambda: self.now)
        self.policy = dict(window="work", start=90, until=1000, max_runs=1, issues=[42],
                           features=["tests", "browser"], project="lab", image=IMAGE,
                           reader_key="/private/reader", publisher_key="/private/publisher")

    def test_full_route_cross_author_dedupe_and_post_recovery(self):
        issue, repo = 42, REPO
        base = git("rev-parse", "29fd98b").decode().strip()
        receive = self.root / "receive.git"
        subprocess.run(["git", "init", "--bare", "--quiet", str(receive)], check=True)

        def git_call(*args):
            return git(*(str(receive) if item == "origin" else item for item in args))

        users = {name: {"login": name, "type": "User"} for name in ("semen", "tolya")}
        bot = {"login": PROFILES["publisher"].login, "type": "Bot", "id": 123}
        instant = datetime.fromtimestamp(self.now, timezone.utc).isoformat()
        messages = [
            {"id": i, "user": users[name], "body": "/coordinator-v3 release-a",
             "issue_url": f"https://api.github.com/repos/{repo}/issues/{issue}",
             "created_at": instant, "updated_at": instant}
            for i, name in ((101, "semen"), (102, "tolya"))
        ]
        posts = []
        fetched_roles = []

        def api(path, *, method, data, paginate):
            local = path.split("/", 3)[3]
            if method == "POST":
                note = dict(user=bot, body=data["body"], html_url="https://example.test/unique")
                posts.append(note)
                messages.append({"id": 103, "created_at": instant, **note})
                raise Deferred
            if local == f"issues/{issue}/comments?per_page=100":
                return [messages]
            if local == f"issues/{issue}":
                return {"state": "open", "title": "Fixture", "body": "Фикстура автономного маршрута."}
            if local == "git/ref/heads/main":
                return {"object": {"sha": base}}
            if local.startswith("collaborators/"):
                return {"permission": "write"}
            return next(message for message in messages if str(message["id"]) == local.rsplit("/", 1)[-1])

        class Transport:
            retry_at = 0
            clock = monotonic = lambda _: self.now

            @contextmanager
            def installed(self):
                reset = API_TRANSPORT.set(api)
                try:
                    yield
                finally:
                    API_TRANSPORT.reset(reset)

            def permit(self):
                return None

            def credential(self):
                return "fixture"

            def publisher(self, expected):
                self_test.assertEqual(expected, bot["login"])
                return lambda user: user == bot

            git = staticmethod(git_call)

        self_test = self
        sandbox = Sandbox()

        def get_token(root, role, key, now):
            fetched_roles.append(role)
            return Transport()

        def tick():
            queue = Queue(self.path, clock=lambda: self.now)
            return autonomy.tick(queue, self.root, self.policy, get_token=get_token,
                                 advance_runs=lambda *a, **kw: advance(*a, sandbox_factory=lambda *_: sandbox, **kw))

        calls = []

        def adapter(job, work, home, previous, cancelled):
            role = job["role"]
            calls.append(role)
            payload = json.loads(job["prompt"].rsplit("\nКонтекст: ", 1)[1])
            if role == "analyst":
                answer = demo_fixture.plan("dependency")
                for entry in answer["tasks"]:
                    entry["mcp_category"] = ""
            else:
                answer = demo_fixture.model(role, "", payload, job["schema"])["answer"]
            return previous or str(uuid4()), answer, None

        def request(action, payload):
            return getattr(self.queue, action)(**payload)

        workers = [Worker(request, self.root / name, name, name + "-account", "fixture", adapter, mode="github")
                   for name in ("third", "tolya", "semen")]
        with patch.dict(os.environ, COORDINATOR_ACTORS="semen tolya"):
            first = tick()["admitted"]
            self.assertIsNotNone(first)
            for _ in range(10):
                for worker in workers:
                    worker.once()
                tick()
                if self.queue.status()["runs"][0]["status"] == "passed":
                    break
            self.assertEqual(self.queue.status()["runs"][0]["status"], "passed")
            self.assertEqual(calls, ["analyst", "developer", "interface", "developer", "interface", "tester"])
            with self.assertRaises(Deferred):
                tick()
            self.assertEqual(tick(), {"mode": "backoff"})
            self.now += 31
            self.assertEqual(tick(), {"published": "https://example.test/unique"})
            self.assertEqual(tick(), {"admitted": first})
            self.assertEqual(tick(), {"admitted": None})
        self.assertEqual(len(posts), 1)
        self.assertIn("@semen", posts[0]["body"])
        self.assertNotIn("@tolya", posts[0]["body"])
        with transaction(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM runs").fetchone()[0], 1)
        ref_sha = git_call("ls-remote", "--refs", "origin").decode().split()[0]
        self.assertIn(ref_sha, posts[0]["body"])
        self.assertEqual(fetched_roles.count("publisher"), 2)

    def test_window_budget_and_lease_cutoff(self):
        auto = {"window": "work", "until": 300, "max_runs": 1}
        spec = dict(repo=REPO.lower(), issue=42, actor="semen", request="one", mode="fixture", automation=auto)
        run = self.queue.submit(spec)
        self.assertEqual(self.queue.submit(dict(spec, actor="tolya")), run)
        with self.assertRaisesRegex(Conflict, "automation_busy"):
            self.queue.submit(dict(spec, request="two"))
        self.queue.register("third", "owner", "fixture")
        self.queue.step(run, "analyst", 0, {})
        job = self.queue.claim("third", "owner")
        self.queue.heartbeat("third", "owner", job["id"], job["attempt"])
        self.now = 301
        with self.assertRaisesRegex(Conflict, "lease_expired"):
            self.queue.complete("third", "owner", job["id"], job["attempt"], answer={})
        self.assertEqual(autonomy.tick(self.queue, self.root, dict(self.policy, until=300), get_token=Mock()), {"mode": "closed"})
        self.assertEqual(self.queue.status()["runs"][0]["status"], "cancelled")

    def test_budget_persists_and_near_deadline_no_new_turn_is_claimed(self):
        auto = {"window": "work", "until": 150, "max_runs": 1}
        spec = dict(repo=REPO.lower(), issue=42, actor="semen", request="one", mode="fixture", automation=auto)
        run = self.queue.submit(spec)
        self.queue.step(run, "analyst", 0, {})
        self.queue.register("third", "owner", "fixture")
        self.assertIsNone(self.queue.claim("third", "owner"))
        self.queue.finish(run, {"status": "cancelled"})
        reopened = Queue(self.path, clock=lambda: self.now)
        with self.assertRaisesRegex(Conflict, "automation_budget"):
            reopened.submit(dict(spec, request="two"))

    def test_rotation_keeps_valid_role_and_atomically_replaces_expired_bundle(self):
        def mint(profile, key, target):
            target.write_text(profile.role)
            target.chmod(0o600)

        fresh = Mock()
        with patch.object(autonomy.app_auth, "load_bundle", return_value=fresh), patch.object(
                autonomy.app_auth, "mint", side_effect=mint) as observed:
            autonomy.token(self.root, "reader", "/key", self.now)
            autonomy.token(self.root, "reader", "/key", self.now)
            self.assertEqual(observed.call_count, 1)
            fresh.require_fresh.side_effect = Blocked("expired")
            autonomy.token(self.root, "reader", "/key", self.now)
            autonomy.token(self.root, "publisher", "/other-key", self.now)
            self.assertEqual([call.args[0].role for call in observed.call_args_list],
                             ["reader", "reader", "publisher"])
        self.assertEqual((self.root / "auto-reader.json").read_text(), "reader")
        self.assertEqual((self.root / "auto-publisher.json").read_text(), "publisher")
