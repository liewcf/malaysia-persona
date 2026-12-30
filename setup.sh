#!/bin/sh
set -eu
umask 077
CDPATH='' cd -P "$(dirname "$0")"

fail() { echo "$*" >&2; exit 1; }

case "$#:${1-}" in
    0:|1:--codex) ;;
    1:--help) echo "Usage: ./setup.sh [--codex]"; exit 0 ;;
    *) fail "Usage: ./setup.sh [--codex]" ;;
esac
if [ "${1-}" = --codex ] && [ "${CODEX_HOME:-$HOME/.codex}" != "$HOME/.codex" ]; then
    fail "Custom CODEX_HOME detected. Follow manual MCP configuration in docs/setup.md."
fi

echo "Malaysia Personas"
case "$(uname -s)/$(uname -m)" in
    Darwin/arm64) ;;
    Linux/x86_64|Linux/aarch64) echo "Linux support is experimental. See docs/setup.md." ;;
    *) fail "Unsupported automatic setup. See platform support in docs/setup.md." ;;
esac
command -v uv >/dev/null || fail "Install uv first (brew install uv on macOS). See docs/setup.md."
[ ! -L .venv ] || fail "Refusing a linked .venv. See docs/setup.md."
python=.venv/bin/python
pending=.venv/.malaysia-personas-installing
if [ ! -e .venv ]; then
    echo "Preparing Python 3.14…"
    uv venv --quiet --python 3.14 .venv
    touch "$pending"
fi
[ -x "$python" ] && [ -f .venv/pyvenv.cfg ] || fail "Incomplete .venv. See docs/setup.md."
"$python" -I - <<'PY'
import os
import sys

if sys.version_info < (3, 12) or sys.prefix == sys.base_prefix or not os.path.samefile(sys.prefix, ".venv"):
    raise SystemExit("Incompatible .venv. Existing files preserved. See docs/setup.md.")
PY

# Only install into an environment created by this installer. Leave working clients alone.
if [ -f "$pending" ]; then
    echo "Installing pinned packages and the local CLI…"
    uv pip install --quiet --python "$python" --only-binary :all: --require-hashes \
        -r requirements.lock -r requirements-build.lock
    # Build the editable checkout with the verified backend, without fetching build dependencies.
    uv pip install --quiet --python "$python" --offline --no-build-isolation --no-deps -e .
fi
uv pip check --quiet --offline --no-cache --python "$python"
"$python" -I - <<'PY'
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import os

try:
    for line in Path("requirements.lock").read_text().splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "--hash=")):
            continue
        pin = line.split()[0]
        package, expected = pin.split("==")
        if version(package) != expected:
            raise SystemExit(f"Expected {pin}. Review .venv in docs/setup.md.")
    import malaysia_personas
except (PackageNotFoundError, ImportError):
    raise SystemExit("Incomplete .venv. See docs/setup.md for manual installation.")
if Path(malaysia_personas.__file__).resolve().parent != Path.cwd() / "src/malaysia_personas":
    raise SystemExit("The existing .venv belongs to another checkout. See docs/setup.md.")
for name in ("personas", "personas-mcp"):
    if not os.access(Path(".venv/bin") / name, os.X_OK):
        raise SystemExit(f"Missing {name} executable. See docs/setup.md.")
PY
if [ -f "$pending" ]; then
    rm "$pending"
fi

if [ ! -e manifest.json ] && [ ! -L manifest.json ]; then
    echo "Downloading NVIDIA Nemotron-Personas-Malaysia (~300 MB). Rerun ./setup.sh if interrupted."
    "$python" -I -m malaysia_personas.acquire
fi
echo "Verifying dataset integrity…"
verification=$(./personas verify --json) || fail "Existing data preserved. See troubleshooting in docs/setup.md."
panel=$(./personas panel --diverse --state Sabah --state Sarawak --count 4 --seed 42 --fields state,district,age --json)
printf '%s\n' "$verification" "$panel" | "$python" -I -c '
import json
import sys

verified, panel = map(json.loads, sys.stdin)
if panel["shortfall"] or verified["revision"] != panel["revision"]:
    raise SystemExit("Unexpected sample panel. Check ./personas info.")
rows = verified["rows"]
print(f"Verified {rows:,} synthetic profiles from NVIDIA (CC BY 4.0).")
print("Your first panel\n")
print("{:<20} {:<15} {}".format("District", "State", "Age"))
for p in panel["profiles"]:
    print("{district:<20} {state:<15} {age}".format(**p))
print()
'

if [ "${1-}" = --codex ]; then
    "$python" -I scripts/install_local.py
fi
echo "Malaysia Personas is ready. Try ./personas info or ./personas sample --count 5"
