"""Issue and check short-lived, repository-scoped installation credentials for the manual pilot."""

import argparse
import base64
from dataclasses import dataclass, field
from datetime import datetime
import json
import os
from pathlib import Path
import re
import stat
import subprocess
from tempfile import NamedTemporaryFile, TemporaryDirectory
import time
from urllib.parse import quote
from urllib.request import Request, build_opener

from coordinator.context import Blocked

from .transport import NoRedirect

REPO = "cryptospacerus-maker/forY-cassa-"
REPO_ID = 1463348388
HOST = "https://api.github.com"
GIT_URL = f"https://github.com/{REPO}.git"
TOKEN = re.compile(r"ghs_[A-Za-z0-9_.-]{1,4096}")
FORMAT = "coordinator-v3-installation-v1"


@dataclass(frozen=True)
class Profile:
    role: str
    app_id: int
    installation_id: int

    @property
    def slug(self):
        return f"yookassa-coordinator-{self.role}"

    @property
    def login(self):
        return f"{self.slug}[bot]"

    @property
    def permissions(self):
        access = "read" if self.role == "reader" else "write"
        return {"metadata": "read", "contents": access, "issues": access}


PROFILES = {
    "reader": Profile("reader", 5976104, 187073974),
    "publisher": Profile("publisher", 5976202, 187074867),
}


@dataclass(frozen=True)
class Installation:
    profile: Profile
    bot_id: int
    expires_at: float
    token: str = field(repr=False)

    def require_fresh(self, now, margin=0):
        if not now + margin < self.expires_at <= now + 3700:
            raise Blocked("GitHub API недоступен: выпустите новый installation token.")

    def matches(self, user):
        return (user.get("id") == self.bot_id and user.get("type") == "Bot"
                and user.get("login", "").lower() == self.profile.login)

    def git(self, *args, data=None):
        # Git supplies these fields on stdin. Only answer get for the pinned HTTPS repo.
        helper = """!f() {
            [ "$1" = get ] || exit 0
            while IFS= read -r line && [ -n "$line" ]; do
                case "$line" in
                    protocol=*) protocol=${line#*=} ;;
                    host=*) host=${line#*=} ;;
                    path=*) path=${line#*=} ;;
                esac
            done
            [ "$protocol" = https ] && [ "$host" = github.com ] || exit 0
            case "$path" in
                "$V3_APP_GIT_REPO"|"$V3_APP_GIT_REPO.git")
                    printf 'username=x-access-token\npassword=%s\n' "$V3_APP_GIT_TOKEN" ;;
            esac
        }; f"""
        store_path = os.environ.get("COORDINATOR_V3_GIT_STORE")
        if not store_path:
            raise Blocked("Для GitHub App требуется настроенный bare Git store.")
        objects = Path(store_path).absolute() / "objects"
        if not objects.is_dir():
            raise Blocked("Каталог объектов bare Git store недоступен.")

        try:
            with TemporaryDirectory(prefix="v3-app-git-") as directory:
                # Use a fresh bare repo and share only the objects. The source store's
                # config, includes, refs, hooks and remote URLs are never loaded here.
                env = {key: os.environ[key] for key in ("PATH", "LANG") if key in os.environ}
                env.update(HOME=directory, XDG_CONFIG_HOME=directory,
                           GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                           GIT_ALLOW_PROTOCOL="https",
                           GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="/bin/false")
                subprocess.run(["git", "init", "--bare", "--template=", "--object-format=sha1"],
                               cwd=directory, env=env, capture_output=True, check=True, timeout=5)
                with (Path(directory) / "config").open("a", encoding="utf-8") as config:
                    config.write(f'[remote "origin"]\n\turl = {GIT_URL}\n')
                env.update(GIT_OBJECT_DIRECTORY=str(objects),
                           V3_APP_GIT_REPO=REPO, V3_APP_GIT_TOKEN=self.token)
                return subprocess.run(
                    ["git", "--git-dir", directory,
                     "-c", "core.hooksPath=/dev/null", "-c", f"credential.helper={helper}",
                     "-c", "credential.useHttpPath=true", "-c", "http.sslVerify=true",
                     "-c", "http.followRedirects=false", "-c", "maintenance.auto=false",
                     "-c", "push.followTags=false", "-c", "push.recurseSubmodules=no", *args],
                    cwd=directory, env=env, input=data, capture_output=True, check=True, timeout=30,
                ).stdout
        except (OSError, subprocess.SubprocessError):
            raise Blocked("Операция Git завершилась ошибкой.") from None


def load_bundle(path, raw, role, now):
    try:
        if role not in PROFILES or path.is_symlink() or path.stat().st_mode & 0o077:
            raise ValueError
        data = json.loads(raw)
        profile = PROFILES[role]
        if (data["format"] != FORMAT or data["role"] != role or data["repository"] != REPO
                or data["repository_id"] != REPO_ID or data["app_id"] != profile.app_id
                or data["installation_id"] != profile.installation_id or data["login"] != profile.login
                or data["permissions"] != profile.permissions or type(data["bot_id"]) is not int
                or data["bot_id"] <= 0 or not TOKEN.fullmatch(data["token"])):
            raise ValueError
        expiry = datetime.fromisoformat(data["expires_at"])
        if expiry.tzinfo is None:
            raise ValueError
        credential = Installation(profile, data["bot_id"], expiry.timestamp(), data["token"])
    except (KeyError, TypeError, ValueError, OSError, OverflowError):
        raise Blocked("GitHub API недоступен: неверный профиль или файл installation credentials.") from None
    credential.require_fresh(now)
    return credential


def b64(value):
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def app_jwt(profile, key, now):
    if key.is_symlink() or not stat.S_ISREG(key.stat().st_mode) or key.stat().st_mode & 0o077:
        raise Blocked("PEM должен быть обычным закрытым файлом (0600).")
    claims = {"iss": str(profile.app_id), "iat": int(now) - 60, "exp": int(now) + 120}
    payload = (b64(b'{"alg":"RS256","typ":"JWT"}') + "." + b64(json.dumps(claims).encode())).encode()
    signature = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", str(key.resolve())], input=payload,
        capture_output=True, check=True, timeout=5,
    ).stdout
    return payload.decode() + "." + b64(signature)


def request(path, token, data=None):
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "Coordinator-V3"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    query = Request(f"{HOST}/{path}", headers=headers,
                    data=None if data is None else json.dumps(data).encode())
    try:
        with build_opener(NoRedirect()).open(query, timeout=8) as response:
            raw = response.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024 or response.headers.get("Link"):
                raise ValueError
            return json.loads(raw)
    except (OSError, ValueError):
        raise Blocked(f"GitHub App preflight: запрос {path} отклонён или недоступен.") from None


def check_repository(data):
    repos = data["repositories"]
    if (data["total_count"] != 1 or len(repos) != 1
            or repos[0]["id"] != REPO_ID or repos[0]["full_name"].lower() != REPO.lower()):
        raise Blocked("У installation token должен быть доступ ровно к одному ожидаемому репозиторию.")


def mint(profile, key, output):
    jwt = app_jwt(profile, key, time.time())
    app = request("app", jwt)
    installation = request(f"repos/{REPO}/installation", jwt)
    if (app["id"] != profile.app_id or app["slug"] != profile.slug
            or installation["app_id"] != profile.app_id or installation["id"] != profile.installation_id
            or installation["suspended_at"] is not None or installation["repository_selection"] != "selected"
            or installation["permissions"] != profile.permissions):
        raise Blocked("Проверьте App ID, установку, статус, выбранный репозиторий и точные права.")
    response = request(f"app/installations/{profile.installation_id}/access_tokens", jwt,
                       {"repository_ids": [REPO_ID], "permissions": profile.permissions})
    if response["permissions"] != profile.permissions or not TOKEN.fullmatch(response["token"]):
        raise Blocked("GitHub выдал токен с неожиданными параметрами.")
    token = response["token"]
    check_repository(request("installation/repositories", token))
    bot = request(f"users/{quote(profile.login, safe='')}", token)
    bundle = {"format": FORMAT, "repository": REPO, "repository_id": REPO_ID, "role": profile.role,
              "app_id": profile.app_id, "installation_id": profile.installation_id,
              "login": profile.login, "bot_id": bot["id"], "expires_at": response["expires_at"],
              "permissions": profile.permissions, "token": token}
    raw = json.dumps(bundle)
    with NamedTemporaryFile(dir=output.parent, mode="w", encoding="utf-8") as target:
        credential = load_bundle(Path(target.name), raw, profile.role, time.time())
        if not credential.matches(bot):
            raise Blocked("GitHub вернул неожиданного bot-пользователя.")
        target.write(raw + "\n")
        target.flush()
        os.link(target.name, output)  # Atomic creation without overwriting a previous credential.
    return credential


def main():
    from .api import GitHubAPI

    os.umask(0o077)
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    issue = sub.add_parser("mint")
    issue.add_argument("--private-key", type=Path, required=True)
    issue.add_argument("--output", type=Path, required=True)
    check = sub.add_parser("check")
    check.add_argument("--credential", type=Path, required=True)
    check.add_argument("--issue", type=int, required=True)
    check.add_argument("--actor", required=True)
    for command in (issue, check):
        command.add_argument("--role", choices=PROFILES, required=True)
    args = parser.parse_args()
    try:
        if args.command == "mint":
            credential = mint(PROFILES[args.role], args.private_key, args.output)
        else:
            from coordinator.context import LOGIN, identity

            if not 1 <= args.issue <= 999_999_999:
                raise Blocked("Некорректный номер Issue.")
            actor = identity(args.actor, LOGIN)
            api = GitHubAPI(args.credential, role=args.role)
            credential = api.installation()
            if credential is None:
                raise Blocked("Для проверки нужен installation credential.")
            check_repository(api("installation/repositories"))
            if not credential.matches(api(f"users/{quote(credential.profile.login, safe='')}")):
                raise Blocked("GitHub вернул неожиданного bot-пользователя.")
            api(f"repos/{REPO}/git/ref/heads/main")
            api(f"repos/{REPO}/issues/{args.issue}")
            api(f"repos/{REPO}/issues/{args.issue}/comments?per_page=1")
            if api(f"repos/{REPO}/collaborators/{actor}/permission")["permission"] not in {
                "write", "maintain", "admin",
            }:
                raise Blocked("Инициатору нужны права записи.")
        print(json.dumps({"role": args.role, "login": credential.profile.login, "bot_id": credential.bot_id,
                          "repo": REPO, "expires_at": datetime.fromtimestamp(
                              credential.expires_at).astimezone().isoformat()}))
    except Blocked as error:
        raise SystemExit(str(error)) from None
    except (ValueError, OSError, subprocess.SubprocessError, TypeError, KeyError, IndexError):
        raise SystemExit("GitHub App: проверьте входные файлы, OpenSSL и ответ GitHub.") from None


if __name__ == "__main__":
    main()
