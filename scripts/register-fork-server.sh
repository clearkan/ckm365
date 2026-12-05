#!/usr/bin/env bash
# Re-register the user-scope ckm365 MCP server to run through the fork
# server (CKM-dqgcdk), keeping the registration's existing environment
# (credential paths, roots). Running sessions are not touched: each picks
# up the new registration the next time it starts its server.
#
#   scripts/register-fork-server.sh [--presets mail,calendar,meetings]
#                                   [--root DIR] [--dry-run]
#
# --root sets CKM365_ATTACH_ROOT and CKM365_DOWNLOAD_ROOT to DIR.
# --dry-run prints the new registration and changes nothing.
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
python="$repo/.venv/bin/python"
presets="" root="" dry=0
while [ $# -gt 0 ]; do
  case "$1" in
    --presets) presets=$2; shift 2 ;;
    --root) root=$(cd "$2" && pwd); shift 2 ;;
    --dry-run) dry=1; shift ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done
[ -x "$python" ] || { echo "no venv at $repo/.venv: run uv sync first" >&2; exit 1; }
"$python" -c "import ckm365.shim, mcp" || { echo "this checkout has no fork server" >&2; exit 1; }

# Build the new entry from the current one: same env, same tier flags.
new=$(PRESETS="$presets" ROOT="$root" PYTHON="$python" "$python" - <<'EOF'
import json, os, pathlib, sys
config = json.loads((pathlib.Path.home() / ".claude.json").read_text())
old = config.get("mcpServers", {}).get("ckm365")
if not old:
    sys.exit("no user-scope ckm365 registration to convert")
args = old.get("args", [])
if "serve" not in args:
    sys.exit("the current registration does not run `serve`; convert it by hand")
flags = args[args.index("serve") + 1:]
if os.environ["PRESETS"]:
    if "--preset" in flags:
        flags[flags.index("--preset") + 1] = os.environ["PRESETS"]
    else:
        flags = ["--preset", os.environ["PRESETS"], *flags]
env = dict(old.get("env") or {})
if os.environ["ROOT"]:
    env["CKM365_ATTACH_ROOT"] = env["CKM365_DOWNLOAD_ROOT"] = os.environ["ROOT"]
print(json.dumps({"type": "stdio", "command": os.environ["PYTHON"],
                  "args": ["-m", "ckm365.shim", "serve", *flags], "env": env}))
EOF
)

# Show the shape, never the environment's values.
"$python" -c 'import json,sys; e=json.loads(sys.argv[1]); print("command:", e["command"]); print("args:", " ".join(e["args"])); print("env keys:", ", ".join(sorted(e["env"])) or "-")' "$new"
[ "$dry" = 1 ] && { echo "(dry run: nothing changed)"; exit 0; }
claude mcp remove ckm365 -s user >/dev/null
claude mcp add-json -s user ckm365 "$new"
echo "done: new sessions use the fork server; check with: uv run ckm365 doctor --mcp"
