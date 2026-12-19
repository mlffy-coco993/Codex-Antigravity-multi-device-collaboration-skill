[简体中文](README.md) | [English](README.en.md)

# Dual-Loop Orchestrator

**A generic, zero-hardcoded Mode A orchestrator (Skill + CLI) for multi-device, multi-account, and multi-contributor AI collaboration.**

Built on top of [codex-antigravity-dual-loop](https://github.com/Evanxy666-ux/codex-antigravity-dual-loop)'s OS file-locked state machine, it integrates **cross-device account relay, per-module `git worktree` parallel execution, host integration, and unified Antigravity review patrols** into a handful of short commands—eliminating repetitive copy-pasting and manual polling.

## Who Is This For?

1. **Advisors / Mentors Tracking Student Progress**: Cryptographically bound `commit_sha`, `tree_sha`, and `release_manifest_sha256` submissions; automated 10-minute review patrols (`patrol`); one-command global dashboard (`summary`); and automatic 3-round rework circuit breakers.
2. **Multi-Contributor Team Projects**: Each module gets an isolated `git worktree` and an independent Mode A mailbox so contributors never overwrite each other's files or clobber active writer leases; host integration merges only `MODULE_APPROVED` commits.
3. **Personal Multi-Device & Multi-Account Workflows**: Connect via SSH/Xshell + `tmux` to a central host, run `dual-loop-orch pause` before switching accounts/devices, and run `dual-loop-orch resume` on the next terminal with automatic module detection from `cwd` and zero prompt copy-pasting.

## Quick Install

```sh
git clone https://github.com/mlffy-coco993/Codex-Antigravity-multi-device-collaboration-skill.git
cd Codex-Antigravity-multi-device-collaboration-skill
bash ./install.sh
```

Windows PowerShell:

```powershell
git clone https://github.com/mlffy-coco993/Codex-Antigravity-multi-device-collaboration-skill.git
cd Codex-Antigravity-multi-device-collaboration-skill
.\install.ps1
```

## Quick Start

```sh
# 1. Bootstrap once (single-track relay if --modules-json is omitted)
dual-loop-orch bootstrap \
  --repo /path/to/repo \
  --handoff-root /path/to/handoffs/project \
  --modules-json '[{"name":"auth","branch":"feat/auth","test_cmd":"pytest tests/auth","paths":["src/auth"]}]' \
  --create-worktrees --write-plan

# 2. On any device / Codex account inside a worktree
export CODEX_ACCOUNT=acct1
dual-loop-orch resume
dual-loop-orch pause --note "switching account"
dual-loop-orch submit --summary "auth module verified" --wait

# 3. Host Antigravity patrol & host Codex integration
dual-loop-orch patrol
dual-loop-orch summary
dual-loop-orch resume --role integrator
```

## License

[MIT License](LICENSE)
