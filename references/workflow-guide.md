# Multi-Account & Multi-Module Mode A Guide

## 1. Module configuration format (`--modules-json`)

Pass either a JSON string or a path to a JSON file during `bootstrap`:

```json
[
  {
    "name": "auth",
    "branch": "feat/auth",
    "test_cmd": "pytest tests/auth",
    "paths": ["src/auth", "tests/auth"]
  },
  {
    "name": "ui",
    "branch": "feat/ui",
    "test_cmd": "npm test -- ui",
    "paths": ["src/ui"]
  }
]
```

If you only want **single-track multi-account relay** (no parallel sub-modules), pass `--modules-json '[]'` or omit `--modules-json` to initialize just the primary `integration` track in `repo_root`.

## 2. How `resume` avoids copy-pasting

- **Module auto-detection**: `orch_ctl.py resume` checks `cwd` against every module's `worktree_path` (and falls back to `integrator` if `cwd` is inside `repo_root`).
- **Automatic `--instance-id`**: Uses `<hostname>-<account>-<target>` where `<account>` comes from `CODEX_ACCOUNT` (recommended) or `USER`.
- **Plan extraction**: If `PLAN.md` or `.dual-loop/PLAN.md` has a `## <module>` section, `resume` prints only that section plus the latest `agy_review` findings.

## 3. Recommended SSH / Xshell + `tmux` setup

1. Keep the repository, worktrees, and `--handoff-root` on one central host running Antigravity.
2. From other computers (Windows Xshell or macOS/Linux `ssh`), attach to named `tmux` sessions per module or account:
   - `tmux new -A -s codex-auth` (sets `export CODEX_ACCOUNT=acct1`, `cd <worktree-auth>`)
   - `tmux new -A -s codex-ui` (sets `export CODEX_ACCOUNT=acct2`, `cd <worktree-ui>`)
3. When an account runs low on quota, run `python3 "<ORCH_DIR>/scripts/orch_ctl.py" pause` in that session, switch account/device, attach to the same `tmux` or directory, and run `python3 "<ORCH_DIR>/scripts/orch_ctl.py" resume`.
