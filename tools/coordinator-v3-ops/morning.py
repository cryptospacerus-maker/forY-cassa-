#!/usr/bin/env python3
"""Prepare and supervise the two existing owner Workers for the next approved pilot."""

import argparse
from contextlib import contextmanager, suppress
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import time


RELEASE = "1faef1a03d09d3d31b15305d4cb762c8133ef146"
TREE = "aed901a2651cfb9e7232069592d8c929650ad201"
ORIGINAL_GATE = "aa02611b7f204580bdce636f2ca56959d0eba62470bcf8af35a73840bf0510b9"
ORIGINAL_SOURCE = "476444397c48183d04a3e856e742a33af93fa93f"
URL = "https://github.com/cryptospacerus-maker/forY-cassa-.git"
WORKERS = ("semen", "third")


def git(*arguments):
    env = {key: os.environ[key] for key in ("PATH", "HOME", "TMPDIR") if key in os.environ}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    return subprocess.check_output(
        ["git", "-c", "credential.helper=", "-c", "core.hooksPath=/dev/null", *arguments],
        env=env, text=True, timeout=120,
    ).strip()


def verify_checkout(source):
    if (not source.is_dir() or source.is_symlink()
            or git("-C", str(source), "rev-parse", "HEAD", "HEAD^{tree}").splitlines() != [RELEASE, TREE]
            or git("-C", str(source), "status", "--porcelain", "--untracked-files=all")):
        raise ValueError("Checkout does not match the approved release and tree.")


def ensure_checkout(source):
    if not source.exists() and not source.is_symlink():
        source.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        git("clone", "--no-checkout", URL, str(source))
        git("-C", str(source), "checkout", "--detach", RELEASE)
    verify_checkout(source)


def prepared_gate(bundle, *, install):
    original = (bundle / "worker_gate.py").read_bytes()
    if hashlib.sha256(original).hexdigest() != ORIGINAL_GATE:
        raise ValueError("Original owner gate has the wrong SHA-256.")
    old = f'OLD="{ORIGINAL_SOURCE}"'
    output = ' if a.check:\n'
    text = original.decode("utf-8")
    if text.count(old) != 1 or text.count(output) != 1:
        raise ValueError("Original owner gate has an unexpected layout.")
    text = text.replace(old, f'OLD="{RELEASE}"').replace(
        output, ' print("WORKER_SOURCE",head,flush=True)\n' + output,
    )
    gate = bundle / "worker_gate_pr31.py"
    if install and not gate.exists():
        with gate.open("x", encoding="utf-8") as handle:
            handle.write(text)
    if gate.is_symlink() or not gate.is_file() or gate.read_bytes() != text.encode("utf-8"):
        raise ValueError("Updated owner gate is missing or has been changed.")
    return gate


def approval_deadline(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o077 or info.st_size > 8192):
        raise ValueError("Expected a private, owner-readable approval file.")
    content = json.loads(path.read_text(encoding="utf-8"))
    if not (content.get("issue") == 18 and content.get("live_authorized") is True
            and content.get("one_run_only") is True and content.get("permissions_verified") is True
            and content.get("financial_acceptance") == {"semen": True, "tolya": True}
            and content.get("workers") == ["tolya", *WORKERS]
            and re.fullmatch(r"[a-f0-9]{64}", content.get("run", ""))):
        raise ValueError("Expected the separately approved Issue 18 window.")
    expires = datetime.fromisoformat(content["expires_at"].replace("Z", "+00:00"))
    if expires.tzinfo is None or expires <= datetime.now(timezone.utc):
        raise ValueError("The approval is expired or lacks a timezone.")
    return expires.timestamp()


@contextmanager
def idle_workers(bundle):
    with (bundle / "worker-pr31.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        processes = subprocess.check_output(["ps", "-axo", "command="], text=True, timeout=5)
        if re.search(r"-m coordinator_v3 .*\bworker\b .*--id (?:semen|third)(?:\s|$)", processes):
            raise ValueError("Stop the old semen/third Worker windows before continuing.")
        yield


def run_both(gate, approval, expires):
    children = []
    try:
        for worker in WORKERS:
            if time.time() >= expires:
                raise ValueError("The approval expired before both Workers could start.")
            children.append(subprocess.Popen(
                [sys.executable, str(gate), "--worker", worker, "--start-live", "--approval", str(approval)],
                start_new_session=True,
            ))
        while time.time() < expires:
            if any(child.poll() is not None for child in children):
                raise ValueError("A Worker stopped. Both Workers are being stopped for operator review.")
            time.sleep(0.5)
    finally:
        for child in children:
            if child.poll() is None:
                with suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGINT)
        for child in children:
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                with suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    with suppress(ProcessLookupError):
                        os.killpg(child.pid, signal.SIGKILL)
                    child.wait()
    print("Window expired. Both Workers stopped.", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("update", "start"))
    parser.add_argument("--approval", type=Path)
    args = parser.parse_args()
    if (args.action == "start") != (args.approval is not None):
        parser.error("Supply --approval only for start.")
    os.umask(0o077)
    home = Path.home()
    bundle = home / "Downloads/coordinator-v3-pilot-owner-20261129"
    source = home / ".local/share/coordinator-v3-third" / f"source-{RELEASE}"
    try:
        with idle_workers(bundle):
            if args.action == "update":
                ensure_checkout(source)
                gate = prepared_gate(bundle, install=True)
                for worker in WORKERS:
                    subprocess.run([sys.executable, str(gate), "--worker", worker, "--check"],
                                   check=True, timeout=60)
            else:
                approval = args.approval.absolute()
                expires = approval_deadline(approval)
                verify_checkout(source)
                gate = prepared_gate(bundle, install=False)
                run_both(gate, approval, expires)
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print(f"STOP: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
