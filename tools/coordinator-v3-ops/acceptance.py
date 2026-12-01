"""Read-only incident summary and explicitly approved, one-turn role probes."""

import argparse
from contextlib import closing, contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from coordinator.context import Blocked, digest, identity
from coordinator.engine import make_commit, validate_files
from coordinator.runner import REVIEW
from coordinator_v2.demo_fixture import CLIENT
from coordinator_v2.engine import PLAN, WORK
from coordinator_v2.runtime import FEATURES, IMAGE, DockerSandbox, Project
from coordinator_v3.app_auth import REPO
from coordinator_v3.cli import Adapter, AuthError, CliError, auth_reason, validate
from coordinator_v3.contracts import plan_for_execution, role_contract, task_write_scope
from coordinator_v3.engine import delivery_state
from coordinator_v3.operations import cli_preflight
from coordinator_v3.spike import ROUTES

RUN = "4f733b13e6102adea0ea236d5ce73af94a33670f40b07cc12d0c326dc5018a06"
BASE = "1faef1a03d09d3d31b15305d4cb762c8133ef146"
STAMP = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)")
# Sixth-run lease at 11:25:47.268 UTC and auth at 11:25:56.234 UTC, with clock slack.
INTERFACE_START = datetime.fromisoformat("2026-11-30T11:25:42+00:00")
INTERFACE_END = datetime.fromisoformat("2026-11-30T11:26:02+00:00")


def owned_path(path, kind, forbidden_mode=0o022):
    info = path.lstat()
    if not kind(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & forbidden_mode:
        raise ValueError("Expected a local Worker path owned and controlled by the current user.")
    return path


@contextmanager
def read_worker(root, role):
    with closing(sqlite3.connect((root / "worker.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        worker = ROUTES[role]
        if db.execute("SELECT worker,account FROM identity").fetchall() != [(worker, f"{worker}-owner")]:
            raise ValueError("Worker and account do not match the requested role.")
        yield db


def state_root(role, override):
    root = override if override is not None else Path.home() / ".local/state/coordinator-v3" / ROUTES[role]
    root = root.expanduser().absolute()
    root = owned_path(root.parent.resolve() / root.name, stat.S_ISDIR, 0o077)
    owned_path(root / "worker.sqlite", stat.S_ISREG)
    return root


def interface_incident_stamp(line):
    stamp = STAMP.match(line)
    if stamp:
        try:
            return INTERFACE_START <= datetime.fromisoformat(stamp[0].replace("Z", "+00:00")) <= INTERFACE_END
        except ValueError:
            pass
    return False


def inspect(root, role):
    with read_worker(root, role) as db:
        rows = db.execute("SELECT status,outcome,delivered FROM turns WHERE run=? AND role=?", (RUN, role)).fetchall()
        for status, raw, delivered in rows:
            outcome = json.loads(raw) if raw else {}
            error = outcome.get("error")
            print(json.dumps({"role": role, "state": status, "has_answer": "answer" in outcome,
                              "auth": error == "auth", "delivered": bool(delivered)}))
    hints = interface_hints(root) if role == "interface" else []
    print(json.dumps({"role": role, "records": len(rows), "time_matched_log_hints": hints}))


def interface_hints(root):
    hints = set()
    try:
        codex = owned_path(root / "codex", stat.S_ISDIR)
        profile = owned_path(codex / "interface", stat.S_ISDIR)
        logs = owned_path(profile / "log", stat.S_ISDIR)
    except FileNotFoundError:
        return []
    for path in sorted(logs.glob("*.log*")):
        if path.is_symlink() or not path.is_file():
            continue
        owned_path(path, stat.S_ISREG)
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 2 * 1024 * 1024))
            for raw in stream:
                line = raw.decode("utf-8", errors="replace")
                if not interface_incident_stamp(line):
                    continue
                if not re.search(r"auth|refresh|unauthorized|request failed|http status", line, re.I):
                    continue
                hint = auth_reason(line)
                if hint != "unspecified":
                    hints.add(hint)
    return sorted(hints)


def fixture(role):
    path = "probe.txt"
    if role == "analyst":
        context = {"mcp_categories": {}, "allowed_paths": [path]}
        answer = {"criteria": ["Точный текст"], "blocker": "", "tasks": [
            {"role": "developer", "instruction": "Записать ok.", "paths": [path],
             "depends_on": [], "mcp_category": ""},
        ]}
        contract = PLAN
    elif role == "tester":
        answer = {"sha": "1" * 40, "verdict": "pass", "findings": "Фикстура совпадает."}
        context, contract = {"sha": answer["sha"]}, REVIEW
    else:
        answer = {"summary": "Проба", "files": [{"path": path, "content": "ok\n"}], "check_ids": []}
        context, contract = {"allowed_paths": [path], "allowed_checks": []}, WORK
    return answer, role_contract(role, "Это контроль сериализации. Верни в точности образец JSON.",
                                 context, contract)


def probe(root, role, codex, approval):
    with read_worker(root, role):
        profile = owned_path(owned_path(root / "codex", stat.S_ISDIR) / role, stat.S_ISDIR)
        workspace = owned_path(owned_path(root / "work", stat.S_ISDIR) / role, stat.S_ISDIR)
    binary = cli_preflight(codex)
    expected, (instruction, contract) = fixture(role)
    job = {"prompt": f"{instruction}\n{json.dumps(expected, ensure_ascii=False)}", "schema": contract}
    with TemporaryDirectory(prefix="acceptance-", dir=workspace) as temp:
        env = {key: os.environ[key] for key in ("PATH", "HOME") if key in os.environ}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        subprocess.run(["git", "init", "--quiet", "--template="], cwd=temp, env=env, check=True, timeout=5)
        receipt = workspace / f".acceptance-{approval}.attempt"
        with receipt.open("x"):
            pass
        _, answer, usage = Adapter(binary)(job, Path(temp), profile, None, Event())
    if answer != expected:
        raise CliError("fixture_mismatch")
    print(json.dumps({"role": role, "result": "PASS", "usage": usage}))


def replay(artifact, image):
    info = artifact.lstat()
    if not artifact.is_file() or artifact.is_symlink() or info.st_mode & 0o077 or info.st_size > 262144:
        raise ValueError("Expected a private, bounded JSON artifact.")
    data = json.loads(artifact.read_text(encoding="utf-8"))
    features = set(data["features"])
    if data["run"] != RUN or data["base"] != BASE or not {"tests", "browser"} <= features <= FEATURES:
        raise ValueError("Artifact does not match the sixth run and QA features.")
    identity(image, IMAGE)
    with TemporaryDirectory(prefix="coordinator-v3-replay-") as temp:
        store = Path(temp) / "git"
        source = Path(__file__).resolve().parents[2]
        subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "clone", "--bare", "--no-local",
                        str(source), str(store)], check=True, timeout=30, capture_output=True)
        with patch.dict(os.environ, COORDINATOR_V3_GIT_STORE=str(store)):
            spec = {"base": BASE, "project": "lab", "repo": REPO, "issue": 18, "features": sorted(features)}
            project = Project.load(BASE, "lab")
            scope = task_write_scope(spec)
            validate(data["analyst"], PLAN)
            plan = plan_for_execution(data["analyst"], project, features, BASE, scope)
            roles = {job["role"]: job["paths"] for job in plan["tasks"]}
            if set(roles) != {"developer", "interface"} or roles["interface"] != [scope[1]]:
                raise Blocked("Не подходит назначение файлов для фиксированной подстановки Ксю.")
            validate(data["developer"], WORK)
            allowed_checks = {check.name for check in project.for_role("developer", features)}
            if set(data["developer"]["check_ids"]) - allowed_checks:
                raise Blocked("Сохранённый ответ запросил недопустимую проверку.")
            files = validate_files(data["developer"], roles["developer"])
            files[scope[1]] = CLIENT
            isolated_run = digest(["offline-replay", RUN, files])
            sha = make_commit(BASE, files, isolated_run, 1)
            sandbox = DockerSandbox(image, project, BASE)
            evidence = [sandbox.run(check, sha).data() for check in project.for_role("tester", features)]
            print(json.dumps({"sha": sha, "qa": {item["check"]: item["status"] for item in evidence}}))
            result = {"sha": sha, "round": 1, "checks": [{"sha": sha, "verdict": "pass", "evidence": evidence}]}
            delivery_state(spec, isolated_run, result)
            print(json.dumps({"result": "offline_delivery_gate_pass", "review": "tester_fixture"}))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("inspect", "probe", "replay"))
    parser.add_argument("--role", choices=sorted(ROUTES))
    parser.add_argument("--codex")
    parser.add_argument("--state-root", type=Path, help="Existing private Worker state directory for this role")
    parser.add_argument("--approve-one-turn")
    parser.add_argument("--artifact", type=Path)
    parser.add_argument("--image")
    args = parser.parse_args()
    if args.action == "replay":
        if args.artifact is None or not args.image or args.approve_one_turn or args.role or args.state_root or args.codex:
            parser.error("Replay requires only --artifact and --image.")
    elif args.role is None:
        parser.error("Specify an existing Worker role.")
    os.umask(0o077)
    try:
        if args.action == "inspect":
            inspect(state_root(args.role, args.state_root), args.role)
        elif args.action == "replay":
            replay(args.artifact, args.image)
        else:
            if not args.codex or not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", args.approve_one_turn or ""):
                parser.error("A verified CLI path and separately approved one-turn ID are required.")
            probe(state_root(args.role, args.state_root), args.role, args.codex, args.approve_one_turn)
    except AuthError as error:
        print(json.dumps({"role": args.role, "result": "auth", "stage": error.stage, "hint": error.reason}))
        return 1
    except (OSError, Blocked, CliError, sqlite3.Error, ValueError, subprocess.SubprocessError) as error:
        category = str(error) if isinstance(error, CliError) else type(error).__name__
        print(json.dumps({"role": args.role, "result": category}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
