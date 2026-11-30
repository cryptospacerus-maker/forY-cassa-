"""Offline regression tests for GitHub App issuance, role boundaries and HTTPS Git."""

import base64
from datetime import datetime, timezone
from io import BytesIO
import json
import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from coordinator.context import Blocked
from . import app_auth, github
from .api import GitHubAPI

NOW = 1_800_000_000
TOKEN = "ghs_5976202_fake.jwt-with-hyphen.signature"
REPOSITORIES = {"total_count": 1, "repositories": [{"id": app_auth.REPO_ID, "full_name": app_auth.REPO}]}


def bundle(profile, **changes):
    return dict({"format": app_auth.FORMAT, "role": profile.role, "repository": app_auth.REPO,
                 "repository_id": app_auth.REPO_ID, "app_id": profile.app_id,
                 "installation_id": profile.installation_id, "login": profile.login, "bot_id": 4242,
                 "expires_at": datetime.fromtimestamp(NOW + 3600, timezone.utc).isoformat(),
                 "permissions": profile.permissions, "token": TOKEN}, **changes)


class AppAuthTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "credential"
        self.profile = app_auth.PROFILES["publisher"]
        self.now = NOW

    def save(self, profile, **changes):
        self.path.write_text(json.dumps(bundle(profile, **changes)))
        self.path.chmod(0o600)

    def transport(self, role):
        return GitHubAPI(self.path, role=role, clock=lambda: self.now, opener=Mock())

    def test_exact_role_rejects_swapped_or_overprivileged_credential(self):
        self.save(self.profile)
        with self.assertRaises(Blocked):
            self.transport("reader").installation()
        self.save(self.profile, permissions={**self.profile.permissions, "workflows": "write"})
        with self.assertRaises(Blocked):
            self.transport("publisher").installation()
        self.save(self.profile, repository_id=1)
        with self.assertRaises(Blocked):
            self.transport("publisher").installation()
        self.save(self.profile)
        self.path.chmod(0o644)
        with self.assertRaises(Blocked):
            self.transport("publisher").installation()

    def test_service_stages_reader_with_private_mode_before_serve(self):
        self.save(app_auth.PROFILES["reader"])
        self.path.chmod(0o440)
        with self.assertRaises(Blocked):
            self.transport("reader").installation()

        unit = (Path(__file__).parent / "deploy/coordinator-v3.service").read_text()
        commands = [line.split("=", 1) for line in unit.splitlines() if line.startswith("Exec")]
        # Run the unit's actual copy command against an isolated credential and runtime directory.
        copy = shlex.split(next(value for directive, value in commands
                                if directive == "ExecStartPre" and value.startswith("/usr/bin/install ")))
        commands = dict(commands)
        serve = shlex.split(commands["ExecStart"])
        cleanup = shlex.split(commands["ExecStopPost"])
        staged = serve[serve.index("--reader-token") + 1]
        self.assertEqual(copy[-2], "%d/github-reader")
        self.assertEqual(copy[-1], staged)
        self.assertEqual(cleanup[-1], staged)

        runtime = self.path.parent / "runtime"
        runtime.mkdir(mode=0o700)
        destination = runtime / "github-reader.private"
        subprocess.run([Path(copy[0]).name, *copy[1:-2], str(self.path), str(destination)], check=True)
        self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o440)
        transport = GitHubAPI(destination, role="reader", clock=lambda: self.now, opener=Mock())
        self.assertEqual(transport.installation().token, TOKEN)
        subprocess.run([Path(cleanup[0]).name, *cleanup[1:-1], str(destination)], check=True)
        self.assertFalse(destination.exists())

    def test_raw_installation_token_requires_a_bundle_and_legacy_is_retained(self):
        self.path.write_text(TOKEN)
        with self.assertRaises(Blocked):
            self.transport("publisher").installation()
        self.path.write_text("ghp_legacy")
        transport = self.transport("publisher")
        with patch.object(transport, "request", return_value=({"login": "Legacy"}, None)) as request:
            self.assertTrue(transport.publisher("legacy")({"login": "Legacy"}))
            request.assert_called_once_with("https://api.github.com/user", "GET", None)

    def test_expiry_fences_cached_admission_before_lease_window(self):
        self.save(app_auth.PROFILES["reader"])
        reader = self.transport("reader")
        cache = github.SnapshotCache(reader)
        self.now = NOW + 3565
        with patch.object(github, "current", return_value={"test": True}) as current:
            cache({"issue": 18})
            self.now += 5
            with self.assertRaises(Blocked):
                cache({"issue": 18})
            self.assertEqual(cache.items, {})
            self.assertEqual(current.call_count, 1)

    def test_publisher_verifies_scope_and_bot_without_get_user(self):
        self.save(self.profile)
        transport = self.transport("publisher")
        bot = {"type": "Bot", "id": 4242, "login": self.profile.login}
        with patch.object(transport, "request", side_effect=[(REPOSITORIES, None), (bot, None)]) as request:
            matches = transport.publisher(self.profile.login)
        self.assertTrue(matches(bot))
        self.assertFalse(matches(dict(bot, id=12)))
        self.assertFalse(matches(dict(bot, type="User")))
        self.assertNotIn("/user", [call.args[0].removeprefix(app_auth.HOST) for call in request.call_args_list])
        with patch.object(transport, "request", return_value=({"total_count": 2, "repositories": []}, None)):
            with self.assertRaises(Blocked):
                transport.publisher(self.profile.login)

    def test_reader_uses_modern_token_and_rejects_write_or_other_repository(self):
        self.save(app_auth.PROFILES["reader"])
        reader = self.transport("reader")
        with self.assertRaises(Blocked):
            reader(f"repos/{app_auth.REPO}/issues/1/comments", method="POST", data={})
        with self.assertRaises(Blocked):
            reader("repos/another/repo/issues/1")
        reader.opener.open.assert_not_called()
        response = BytesIO(b'{"state":"open"}')
        response.headers = {}
        reader.opener.open.return_value = response
        self.assertEqual(reader(f"repos/{app_auth.REPO}/issues/18"), {"state": "open"})
        request = reader.opener.open.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), f"Bearer {TOKEN}")

    def test_publisher_http_write_limited_to_issue_comments(self):
        self.save(self.profile)
        publisher = self.transport("publisher")
        for method, route in [("PATCH", "issues/18"), ("POST", "git/refs"), ("POST", "pulls/1/comments")]:
            with self.assertRaises(Blocked):
                publisher(f"repos/{app_auth.REPO}/{route}", method=method, data={})
        publisher.opener.open.assert_not_called()

    def git_store(self):
        store = self.path.parent / "git"
        subprocess.run(["git", "init", "--bare", "--template=", str(store)],
                       capture_output=True, check=True)
        return store

    def test_git_helper_answer_is_scoped_to_exact_https_origin(self):
        credential = app_auth.Installation(self.profile, 4242, NOW + 3600, TOKEN)
        with patch.dict(os.environ, COORDINATOR_V3_GIT_STORE=str(self.git_store())):
            for protocol, host, path in [
                ("https", "github.com", app_auth.REPO + ".git"),
                ("https", "github.com", "another/repo.git"),
                ("http", "github.com", app_auth.REPO),
                ("https", "other.example", app_auth.REPO),
            ]:
                data = f"protocol={protocol}\nhost={host}\npath={path}\n\n".encode()
                if (protocol, host, path) == ("https", "github.com", app_auth.REPO + ".git"):
                    answer = credential.git("credential", "fill", data=data)
                    self.assertIn(b"username=x-access-token", answer)
                    self.assertIn(TOKEN.encode(), answer)
                else:
                    with self.assertRaises(Blocked):
                        credential.git("credential", "fill", data=data)

    def test_git_config_isolates_global_system_local_and_included_settings(self):
        credential = app_auth.Installation(self.profile, 4242, NOW + 3600, TOKEN)
        store = self.git_store()
        home = self.path.parent / "home"
        home.mkdir()
        system_config = self.path.parent / "system-gitconfig"
        included = self.path.parent / "included-gitconfig"
        override = (
            '[http "https://github.com/"]\n'
            '    extraHeader = Authorization: dummy-test-value\n'
            '    sslVerify = false\n'
            '    followRedirects = true\n'
            '[url "https://other.example/"]\n'
            '    insteadOf = https://github.com/\n'
            '    pushInsteadOf = https://github.com/\n'
            '[credential "https://github.com/"]\n'
            '    helper = dummy-helper\n'
        )
        included.write_text(override)
        config_paths = [home / ".gitconfig", system_config, store / "config"]
        original_local = config_paths[-1].read_text()
        with patch.dict(os.environ, {"HOME": str(home), "GIT_CONFIG_SYSTEM": str(system_config),
                                     "GIT_SSL_NO_VERIFY": "1",
                                     "COORDINATOR_V3_GIT_STORE": str(store)}):
            for path in config_paths:
                for via_include in (False, True):
                    with self.subTest(source=path.name, via_include=via_include):
                        prefix = original_local if path == config_paths[-1] else ""
                        content = f'[include]\n    path = "{included}"\n' if via_include else override
                        path.write_text(prefix + content)
                        try:
                            http = credential.git("config", "--get-urlmatch", "http", app_auth.GIT_URL)
                            self.assertEqual(set(http.splitlines()), {
                                b"http.sslverify true", b"http.followredirects false",
                            })
                            for flags in ((), ("--push",)):
                                self.assertEqual(credential.git("remote", "get-url", *flags, "origin").strip(),
                                                 app_auth.GIT_URL.encode())
                            helper = credential.git("config", "--get-urlmatch", "credential.helper", app_auth.GIT_URL)
                            self.assertNotIn(b"dummy-helper", helper)
                        finally:
                            path.write_text(prefix)

    def test_git_reuses_objects_in_existing_bare_store(self):
        credential = app_auth.Installation(self.profile, 4242, NOW + 3600, TOKEN)
        store = self.git_store()
        args = ["git", "--git-dir", str(store)]

        def store_git(*command, data=None):
            return subprocess.run([*args, *command], input=data, capture_output=True, check=True).stdout

        blob = b"object already in the bare store"
        existing = store_git("hash-object", "-w", "--stdin", data=blob).decode().strip()
        with patch.dict(os.environ, COORDINATOR_V3_GIT_STORE=str(store)):
            self.assertEqual(credential.git("cat-file", "blob", existing), blob)
            new_blob = b"object written through the isolated Git process"
            created = credential.git("hash-object", "-w", "--stdin", data=new_blob).decode().strip()
        self.assertEqual(store_git("cat-file", "blob", created), new_blob)

    def mint_responses(self, **changes):
        profile = self.profile
        return [{"id": profile.app_id, "slug": profile.slug},
                dict({"id": profile.installation_id, "app_id": profile.app_id, "suspended_at": None,
                      "repository_selection": "selected", "permissions": profile.permissions}, **changes),
                {key: bundle(profile)[key] for key in ("token", "expires_at", "permissions")},
                REPOSITORIES, {"id": 4242, "type": "Bot", "login": profile.login}]

    def test_mint_uses_exact_repo_and_permissions_and_writes_private_file_without_overwrite(self):
        with patch.object(app_auth, "app_jwt", return_value="signed.jwt"), patch.object(
            app_auth, "request", side_effect=self.mint_responses()
        ) as request, patch.object(app_auth.time, "time", return_value=NOW):
            credential = app_auth.mint(self.profile, Path("key"), self.path)
        self.assertEqual(credential.bot_id, 4242)
        self.assertNotIn(TOKEN, repr(credential))
        self.assertEqual(request.call_args_list[2].args,
                         (f"app/installations/{self.profile.installation_id}/access_tokens", "signed.jwt",
                          {"repository_ids": [app_auth.REPO_ID], "permissions": self.profile.permissions}))
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        with patch.object(app_auth, "app_jwt", return_value="signed.jwt"), patch.object(
            app_auth, "request", side_effect=self.mint_responses()
        ), patch.object(app_auth.time, "time", return_value=NOW), self.assertRaises(FileExistsError):
            app_auth.mint(self.profile, Path("key"), self.path)
        self.assertEqual(json.loads(self.path.read_text()), bundle(self.profile))

    def test_mint_stops_before_token_request_if_wrong_or_suspended_installation(self):
        for changes in ({"suspended_at": "today"}, {"id": 321}, {"repository_selection": "all"}):
            with patch.object(app_auth, "app_jwt", return_value="signed.jwt"), patch.object(
                app_auth, "request", side_effect=self.mint_responses(**changes)
            ) as request, self.assertRaises(Blocked):
                app_auth.mint(self.profile, Path("key"), self.path)
            self.assertEqual(request.call_count, 2)
            self.assertFalse(self.path.exists())


    @unittest.skipUnless(shutil.which("openssl"), "OpenSSL is unavailable")
    def test_rs256_jwt_is_signed_and_short_lived(self):
        key = self.path.with_name("offline.pem")
        public_key = self.path.with_name("offline.pub")
        subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048",
                        "-out", str(key)], capture_output=True, check=True)
        key.chmod(0o600)
        subprocess.run(["openssl", "pkey", "-in", str(key), "-pubout", "-out", str(public_key)], check=True)
        header, claims, signature = app_auth.app_jwt(self.profile, key, NOW).split(".")
        def decode(part):
            return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))

        self.assertEqual(json.loads(decode(header))["alg"], "RS256")
        self.assertEqual(json.loads(decode(claims)),
                         {"iss": str(self.profile.app_id), "iat": NOW - 60, "exp": NOW + 120})
        self.path.write_bytes(decode(signature))
        subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(public_key),
                        "-signature", str(self.path)], input=f"{header}.{claims}".encode(),
                       capture_output=True, check=True)
