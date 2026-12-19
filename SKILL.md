---
name: dual-loop-orchestrator
description: Generic Mode A orchestrator for multi-account Codex relay and multi-module parallel delivery with host Antigravity review and host Codex integration.
whenToUse: Use when starting or resuming a project without hardcoded paths yet, coordinating multiple Codex accounts across SSH/worktrees or parallel project modules with Antigravity as the central reviewer.
license: MIT
---

# Dual-Loop Orchestrator (Generic Mode A)

Coordinate **multi-account Codex relay** and **multi-module parallel work** on a central host using `git worktree`, separate Mode A mailboxes, and one unified Antigravity patrol.

Resolve this skill directory first (`ORCH_DIR` containing `scripts/orch_ctl.py`). Do not assume project paths or modules exist until `.dual-loop/orch.json` is initialized.

## 1. First-time setup (Ask the user via main Antigravity)

Check if `.dual-loop/orch.json` exists in the project (or git common root) by running:

```sh
python3 "<ORCH_DIR>/scripts/orch_ctl.py" summary
```

If no `.dual-loop/orch.json` is found, **ask the user** to confirm:
1. **Repository root** (`repo_root`) and **external mailbox root** (`handoff_root`, must be outside `repo_root`).
2. **Collaboration shape**:
   - **Single-track relay** (different computers/accounts take turns on the same task), or
   - **Multi-module parallel + host integration** (list of modules: `name`, `branch`, optional `test_cmd`, and integration `gates`).
3. **Integration gates**: `CANDIDATE` (local), `CANDIDATE,TAG_AND_PUSH`, or `CANDIDATE,FORMAL_CUTOVER,TAG_AND_PUSH`.

Then initialize once (main Antigravity):

```sh
python3 "<ORCH_DIR>/scripts/orch_ctl.py" bootstrap \
  --repo "<repo_root>" \
  --handoff-root "<handoff_root>" \
  --modules-json '<json-or-file>' \
  --integration-gates "CANDIDATE,TAG_AND_PUSH" \
  --create-worktrees \
  --write-plan
```

After bootstrap, start **one** ten-minute `/schedule` patrol on main Antigravity using `patrol`.

## 2. Codex worker / relay flow (Any computer or account via SSH/worktree)

When a Codex account opens the project root or a module worktree, run **one command** to auto-detect the module from `cwd`, read `.dual-loop/orch.json`, check status, claim or take over the lease, and print the current task context and any prior rejection findings:

```sh
python3 "<ORCH_DIR>/scripts/orch_ctl.py" resume
```

- **Taking over from another Codex account**:
  - Clean handoff: previous account runs `python3 "<ORCH_DIR>/scripts/orch_ctl.py" pause --note "quota switch"`, then the new account simply runs `resume`.
  - Unclean handoff (previous session ended without pausing): new account runs `resume --takeover --stale-sec 0` (confirm the previous session is stopped first).
- **Submitting verified work** (auto-computes commit, tree, and manifest SHA-256, submits, and optionally waits for Antigravity verdict):

```sh
python3 "<ORCH_DIR>/scripts/orch_ctl.py" submit --summary "<what changed and verified>" --receipt "<receipt-file>" --wait
```

## 3. Host Codex integration flow

When modules are approved (`MODULE_APPROVED` / `FINAL_APPROVED`), the host integrator Codex runs:

```sh
python3 "<ORCH_DIR>/scripts/orch_ctl.py" summary
python3 "<ORCH_DIR>/scripts/orch_ctl.py" resume --role integrator
```

Merge the locked `approved_commit_sha` from each approved module into the integration branch, run full integration tests, then submit:

```sh
python3 "<ORCH_DIR>/scripts/orch_ctl.py" submit --role integrator --summary "Integrated approved modules" --receipt "<receipt-file>" --wait
```

## 4. Main Antigravity patrol flow (One patrol for all mailboxes)

On each 10-minute `/schedule` tick, run:

```sh
python3 "<ORCH_DIR>/scripts/orch_ctl.py" patrol
```

- If all mailboxes report `NO_OP` and `integration_ready` is unchanged/not pending review, report status briefly and end the tick.
- For every mailbox marked `REVIEW_REQUIRED`, run `handoff_ctl.py --handoff-dir "<mailbox>" agy-begin-review`, verify inside that target's `worktree_path`, and issue `agy-verdict` (`MODULE_APPROVED` for 1-gate modules; `CANDIDATE_APPROVED` / `FINAL_APPROVED` for integration; or `CHANGES_REQUESTED`).
- When `integration` reaches its terminal approved status, remove the `/schedule` patrol and report final evidence to the user.

See [workflow guide](references/workflow-guide.md) for JSON schema examples and SSH/`tmux` usage.
