#!/bin/bash
set -euo pipefail
umask 077

fail() { printf 'Ошибка: %s\n' "$*" >&2; exit 1; }

action=${1:-install}
[[ $# -le 1 && ( "$action" == install || "$action" == --check ) ]] ||
  fail "Использование: bash setup-macos.sh [--check]"
[[ $(uname -s) == Darwin ]] || fail "Запустите установщик в Terminal на macOS."
[[ $(id -u) != 0 ]] || fail "Запустите под локальным пользователем, без sudo."
for tool in git python3 shasum curl tar; do
  command -v "$tool" >/dev/null || fail "Не найден $tool."
done
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' ||
  fail "Нужен Python 3.10 или новее."

source_sha=476444397c48183d04a3e856e742a33af93fa93f
cli_version=0.172.0
source_url=https://github.com/cryptospacerus-maker/forY-cassa-.git
root="$HOME/.local/share/coordinator-v3-third"
state="$HOME/.local/state/coordinator-v3/third"
source_dir="$root/source-$source_sha"
cli_dir="$root/cli-$cli_version"
codex_bin="$cli_dir/bin/codex"
runtime="$root/runtime"
scratch=
lock=

cleanup() {
  if [[ -n "$scratch" ]]; then
    rm -rf -- "$scratch"
  fi
  if [[ -n "$lock" ]]; then
    rmdir "$lock"
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

private_dir() {
  [[ ! -L "$1" ]] || fail "Обнаружена символьная ссылка: $1"
  if [[ ! -d "$1" && "$action" == install ]]; then
    mkdir -p -- "$1"
  fi
  python3 - "$1" <<'PY'
import os, stat, sys
path = sys.argv[1]
try:
    info = os.lstat(path)
except OSError as error:
    sys.exit(str(error))
if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
    sys.exit(f"Нужен собственный каталог с правами 0700: {path}")
PY
}

private_dir "$root"
mkdir "$root/.setup-lock" 2>/dev/null || fail "Установщик third уже работает или осталась блокировка предыдущего запуска."
lock="$root/.setup-lock"
private_dir "$state"
private_dir "$state/codex"
private_dir "$state/work"

arch=$(uname -m)
if [[ $(sysctl -n hw.optional.arm64 2>/dev/null || true) == 1 ]]; then
  arch=arm64
fi
case "$arch" in
  arm64)
    target=aarch64-apple-darwin
    checksum=0970016d48209a09c4039139629ed79b4a31c5e3d864e792c043419d98fa6466
    ;;
  x86_64)
    target=x86_64-apple-darwin
    checksum=b5e94828f45171f13d81de2b96cae05c0b7e6a7f2f7d3c9d4e748be3d3906c02
    ;;
  *) fail "Неподдерживаемая архитектура Mac: $arch" ;;
esac

for path in "$cli_dir" "$source_dir" "$runtime"; do
  [[ ! -L "$path" ]] || fail "Обнаружена символьная ссылка: $path"
done
scratch=$(mktemp -d "$root/.setup.XXXXXXXX")
mkdir -m 0700 "$scratch/home" "$scratch/codex"
if [[ "$action" == install && ! -e "$cli_dir" ]]; then
  asset="codex-package-$target.tar.gz"
  curl --disable --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --retry 2 \
    "https://github.com/openai/codex/releases/download/rust-v$cli_version/$asset" -o "$scratch/package.tar.gz"
  actual=$(shasum -a 256 "$scratch/package.tar.gz")
  [[ ${actual%% *} == "$checksum" ]] || fail "SHA-256 архива Codex не совпал."
  mkdir -m 0700 "$scratch/cli"
  tar -xzf "$scratch/package.tar.gz" -C "$scratch/cli"
  [[ -x "$scratch/cli/bin/codex" ]] || fail "В официальном пакете нет bin/codex."
  printf '%s\n' "$target $checksum" > "$scratch/cli/release.sha256"
  mv -n "$scratch/cli" "$cli_dir"
fi
private_dir "$cli_dir"
[[ -f "$cli_dir/release.sha256" && ! -L "$cli_dir/release.sha256" &&
   $(cat "$cli_dir/release.sha256") == "$target $checksum" ]] ||
  fail "Локальный CLI не соответствует закреплённому пакету."
for name in codex codex-code-mode-host codex-exec-server; do
  [[ -f "$cli_dir/bin/$name" && ! -L "$cli_dir/bin/$name" && -x "$cli_dir/bin/$name" ]] ||
    fail "Не найден бинарник пакета: $name"
done
printf 'Codex package: %s, SHA-256 закреплён\n' "$target"

if [[ "$action" == install && ! -e "$source_dir" ]]; then
  git -c core.hooksPath=/dev/null clone --no-checkout --single-branch --branch main "$source_url" "$scratch/source"
  git -C "$scratch/source" -c core.hooksPath=/dev/null checkout --detach "$source_sha"
  mv -n "$scratch/source" "$source_dir"
fi
private_dir "$source_dir"
[[ $(git -C "$source_dir" rev-parse HEAD) == "$source_sha" &&
   $(git -C "$source_dir" remote get-url origin) == "$source_url" &&
   -z $(git -C "$source_dir" status --porcelain) ]] ||
  fail "Нужен чистый checkout закреплённого SHA из проектного репозитория."

if [[ "$action" == install && ! -e "$runtime" ]]; then
  python3 -m venv --without-pip "$runtime"
fi
private_dir "$runtime"
python="$runtime/bin/python"
[[ -x "$python" ]] || fail "В отдельной venv нет Python."

for role in analyst tester; do
  private_dir "$state/codex/$role"
  private_dir "$state/work/$role"
done

cd "$source_dir"
env -i PATH="$PATH" HOME="$scratch/home" CODEX_HOME="$scratch/codex" LANG=C \
  "$python" - "$state" "$codex_bin" "$action" <<'PY'
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import stat
import sys

from coordinator_v3.operations import SUPPORTED_CLI, cli_preflight
from coordinator_v3.worker import Worker

state = Path(sys.argv[1])
binary, action = sys.argv[2:]
config = b'cli_auth_credentials_store = "file"\nforced_login_method = "chatgpt"\n'


def validate_file(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
        sys.exit(f"Нужен собственный обычный файл с правами 0600: {path}")


def offline_guard(*args, **kwargs):
    raise RuntimeError("Сеть Worker и вызовы модели отключены при подготовке")


def check_state():
    if os.path.lexists(state / "worker.token"):
        sys.exit("В состоянии уже существует worker.token. Офлайн-подготовка остановлена.")
    for role in ("analyst", "tester"):
        home = state / "codex" / role
        if os.path.lexists(home / "auth.json"):
            sys.exit(f"Профиль {role} уже содержит auth.json. Файл оставлен без изменений.")
        setting = home / "config.toml"
        if action == "install" and not os.path.lexists(setting):
            with setting.open("xb") as output:
                output.write(config)
        validate_file(setting)
        if setting.read_bytes() != config:
            sys.exit(f"Существующий config.toml роли {role} отличается от офлайн-профиля.")
    db_file = state / "worker.sqlite"
    if action == "install" and not os.path.lexists(db_file):
        Worker(offline_guard, state, "third", "third-owner", SUPPORTED_CLI, offline_guard, mode="github")
    validate_file(db_file)
    with closing(sqlite3.connect(db_file.as_uri() + "?mode=ro", uri=True)) as db:
        binding = db.execute("SELECT worker, account FROM identity").fetchall()
        count = db.execute("SELECT count(*) FROM turns").fetchone()[0]
    if binding != [("third", "third-owner")] or count != 0:
        sys.exit("Ожидалась пустая база с привязкой third / third-owner.")
    print("Worker third / third-owner, два отдельных CODEX_HOME и рабочих каталога, turns=0")


check_state()
cli_preflight(binary)
print(f"{SUPPORTED_CLI}: версия, exec help и resume help подтверждены")
PY

for role in analyst tester; do
  (
    cd "$state/work/$role"
    env -i PATH="$PATH" HOME="$scratch/home" CODEX_HOME="$scratch/codex" LANG=C \
      "$codex_bin" sandbox -c 'sandbox_mode="read-only"' /usr/bin/true
    printf 'Native sandbox read-only PASS: %s\n' "$role"
  )
done

if [[ "$action" == --check ]]; then
  env -i PATH="$PATH" HOME="$scratch/home" CODEX_HOME="$scratch/codex" LANG=C \
    "$python" -m unittest coordinator_v3.test_spike coordinator_v3.test_v3 coordinator_v3.test_hardening -v
fi

printf '%s\n' "V3_STATE=$state" "V3_CODEX_BIN=$codex_bin" \
  "Авторизация и подключение Worker ожидают отдельного подтверждения."
