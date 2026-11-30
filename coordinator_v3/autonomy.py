"""Opt-in unattended ticks using the V3 admission and publication path."""

from datetime import datetime
import json
import os
from pathlib import Path
import stat
import subprocess
from tempfile import TemporaryDirectory

from coordinator.context import Blocked, comments, identity
from coordinator_v2.runtime import CHECK_ID, FEATURES, IMAGE

from . import app_auth, github
from .api import GitHubAPI
from .engine import Deferred, advance
from .queue import Conflict, encode, transaction


def timestamp(value):
    date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if date.tzinfo is None:
        raise ValueError("Timestamp requires a timezone.")
    return date.timestamp()


def config(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > 8192:
        raise Blocked("Конфигурация автономности должна быть закрытым файлом.")
    raw = json.loads(path.read_text(encoding="utf-8"))
    start, end = timestamp(raw["starts_at"]), timestamp(raw["expires_at"])
    issues, features, budget = raw["issues"], raw["features"], raw["max_runs"]
    if (not 0 < end - start <= 86400 or type(budget) is not int or not 1 <= budget <= 8
            or not 1 <= len(issues) <= 8 or len(set(issues)) != len(issues)
            or any(type(issue) is not int or not 1 <= issue <= 999999999 or issue == 18 for issue in issues)
            or not set(features) <= FEATURES or not set(features) & {"tests", "browser"}):
        raise Blocked("Некорректны срок, область, QA или бюджет автоматического окна.")
    answer = dict(window=identity(raw["window"], CHECK_ID), start=start, until=end, max_runs=budget,
                  issues=sorted(issues), features=sorted(set(features)),
                  project=identity(raw["project"], CHECK_ID), image=identity(raw["image"], IMAGE),
                  reader_key=raw["reader_key"], publisher_key=raw["publisher_key"])
    if any(not Path(answer[f"{role}_key"]).is_absolute() for role in ("reader", "publisher")):
        raise Blocked("Для раздельных PEM нужны абсолютные пути.")
    if Path(answer["reader_key"]).resolve() == Path(answer["publisher_key"]).resolve():
        raise Blocked("Reader и Publisher требуют отдельных ключей.")
    return answer


def token(root, role, key, now):
    target = root / f"auto-{role}.json"
    try:
        current = app_auth.load_bundle(target, target.read_text(encoding="utf-8"), role, now)
        current.require_fresh(now, 180)
    except (OSError, Blocked):
        with TemporaryDirectory(dir=root) as tmp:
            staged = Path(tmp) / "installation.json"
            app_auth.mint(app_auth.PROFILES[role], Path(key), staged)
            os.replace(staged, target)
    return GitHubAPI(target, role=role)


def setup(queue, policy):
    with transaction(queue.path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS auto_windows (id TEXT PRIMARY KEY, policy TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS auto_cursors (
            window TEXT NOT NULL, issue INTEGER NOT NULL, comment INTEGER NOT NULL, PRIMARY KEY(window,issue))""")
        db.execute("CREATE TABLE IF NOT EXISTS auto_backoff (window TEXT PRIMARY KEY, until REAL NOT NULL)")
        packed = encode(policy)
        db.execute("INSERT OR IGNORE INTO auto_windows VALUES (?,?)", (policy["window"], packed))
        if db.execute("SELECT policy FROM auto_windows WHERE id=?", (policy["window"],)).fetchone()[0] != packed:
            raise Blocked("Параметры уже принятого окна изменились.")


def import_next(queue, policy, reader):
    repo, window = app_auth.REPO, policy["window"]
    with transaction(queue.path) as db:
        if db.execute("""SELECT 1 FROM runs WHERE status='pending' OR published='posting'
            OR (json_extract(spec,'$.automation') IS NOT NULL AND published IS NULL)""").fetchone():
            return None
        if db.execute("""SELECT 1 FROM jobs j LEFT JOIN reviews r ON r.job=j.id
            WHERE j.error='uncertain' AND (r.resolution IS NULL OR r.resolution='outcome_unknown')""").fetchone():
            return None
    for issue in policy["issues"]:
        with transaction(queue.path) as db:
            row = db.execute("SELECT comment FROM auto_cursors WHERE window=? AND issue=?", (window, issue)).fetchone()
            cursor = row[0] if row else 0
        with reader.installed():
            items = sorted(comments(repo, issue), key=lambda item: item["id"])
            for item in items:
                if item["id"] <= cursor or timestamp(item["created_at"]) < policy["start"]:
                    continue
                run = None
                if github.COMMAND.fullmatch((item.get("body") or "").strip()):
                    try:
                        run = github.ingest(queue, repo, issue, item["id"], policy["project"], policy["features"],
                                            policy["image"], git_call=reader.git, observed=item,
                                            automation={key: policy[key] for key in ("window", "until", "max_runs")})
                    except Conflict as error:
                        if str(error) not in {"automation_busy", "automation_budget", "automation_window_closed"}:
                            raise
                        return None
                    except Blocked as error:
                        if str(error) not in {"Команда изменилась после обнаружения.",
                                              "Для V3 нужен точный комментарий пользователя в указанном Issue.",
                                              "Инициатор отсутствует в COORDINATOR_ACTORS.",
                                              "Инициатору нужны права записи в репозиторий."}:
                            raise
                with transaction(queue.path) as db:
                    db.execute("""INSERT INTO auto_cursors VALUES (?,?,?) ON CONFLICT(window,issue)
                        DO UPDATE SET comment=MAX(comment,excluded.comment)""", (window, issue, item["id"]))
                if run:
                    return run
    return None


def tick(queue, root, policy, *, get_token=token, advance_runs=advance):
    setup(queue, policy)
    now = queue.clock()
    if not policy["start"] <= now < policy["until"]:
        queue.revoke()
        if now >= policy["until"]:
            with transaction(queue.path) as db:
                expired = db.execute("""SELECT id FROM runs WHERE status='pending'
                    AND json_extract(spec,'$.automation.until')<=?""", (now,)).fetchall()
            for row in expired:
                queue.finish(row["id"], {"status": "cancelled", "reason": "Автоматическое окно завершено."})
        return {"mode": "closed"}
    with transaction(queue.path) as db:
        wait = db.execute("SELECT until FROM auto_backoff WHERE window=?", (policy["window"],)).fetchone()
    if wait and wait[0] > now:
        queue.revoke()
        return {"mode": "backoff"}
    transports = []
    try:
        reader = get_token(root, "reader", policy["reader_key"], now)
        transports.append(reader)
        with transaction(queue.path) as db:
            outgoing = db.execute("""SELECT id FROM runs WHERE status!='pending'
                AND json_extract(spec,'$.automation.window')=?
                AND (published IS NULL OR published='posting') ORDER BY rowid LIMIT 1""",
                (policy["window"],)).fetchone()
        if outgoing:
            publisher = get_token(root, "publisher", policy["publisher_key"], queue.clock())
            transports.append(publisher)
            login = app_auth.PROFILES["publisher"].login
            matches = publisher.publisher(login)
            with publisher.installed():
                url = github.publish(queue, outgoing["id"], matches, git_call=publisher.git)
            return {"published": url}
        run = import_next(queue, policy, reader)
        advance_runs(queue, root, github.SnapshotCache(reader), auto_window=policy["window"])
        if reader.retry_at > reader.monotonic():
            raise Deferred
        return {"admitted": run}
    except (OSError, Blocked, Deferred, Conflict, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        queue.revoke()
        delay = max([30, *(transport.retry_at - transport.monotonic() for transport in transports)])
        with transaction(queue.path) as db:
            db.execute("INSERT OR REPLACE INTO auto_backoff VALUES (?,?)",
                       (policy["window"], queue.clock() + delay))
        raise
