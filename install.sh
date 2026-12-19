#!/usr/bin/env bash
set -euo pipefail

SOURCE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
PYTHON_BIN="${PYTHON:-python3}"
BIN_DIR="${BIN_DIR:-$HOME/.local/bin}"
SKIP_TEST=0

while (( $# > 0 )); do
  case "$1" in
    --skip-test) SKIP_TEST=1 ;;
    --bin-dir)
      if (( $# < 2 )); then echo "Missing --bin-dir value" >&2; exit 2; fi
      BIN_DIR="$2"
      shift
      ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

"$PYTHON_BIN" - "$SOURCE_DIR" "$BIN_DIR" "$SKIP_TEST" <<'PY'
import os
from pathlib import Path
import shutil
import subprocess
import sys

src = Path(sys.argv[1]).resolve()
bin_dir = Path(sys.argv[2]).expanduser().resolve()
skip_test = sys.argv[3] == "1"

required = (
    "SKILL.md",
    "LICENSE",
    "references/workflow-guide.md",
    "scripts/orch_ctl.py",
    "scripts/test_orch_ctl.py",
)

targets = [
    Path.home() / ".gemini" / "config" / "skills" / "dual-loop-orchestrator",
    Path.home() / ".agents" / "skills" / "dual-loop-orchestrator",
    Path.home() / ".codex" / "skills" / "dual-loop-orchestrator",
]

for dst in targets:
    if dst.exists():
        shutil.rmtree(dst)
    for rel in required:
        sfile = src / rel
        dfile = dst / rel
        dfile.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(sfile, dfile)
        if os.name != "nt" and sfile.suffix == ".py":
            dfile.chmod(0o755)

primary_cli = targets[0] / "scripts" / "orch_ctl.py"
bin_dir.mkdir(parents=True, exist_ok=True)
wrapper = bin_dir / "dual-loop-orch"
wrapper.write_text(
    f"#!/usr/bin/env bash\nexec {sys.executable} -B \"{primary_cli}\" \"$@\"\n",
    encoding="utf-8",
)
wrapper.chmod(0o755)

if not skip_test:
    subprocess.run(
        [sys.executable, "-B", "-m", "unittest", "discover", "-s", str(targets[0] / "scripts"), "-p", "test_*.py", "-v"],
        check=True,
    )

print("Installed skill to:")
for dst in targets:
    print(f"  - {dst}")
print(f"Installed CLI command: {wrapper}")
PY
