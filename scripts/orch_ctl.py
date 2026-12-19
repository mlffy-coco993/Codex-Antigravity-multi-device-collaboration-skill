#!/usr/bin/env python3
"""Generic Mode A orchestrator for multi-account Codex relay and multi-module delivery."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CONFIG_REL_PATH = Path(".dual-loop/orch.json")
PLAN_REL_PATH = Path(".dual-loop/PLAN.md")
MODULE_TERMINAL_VERDICT = "MODULE_APPROVED"
INTEGRATION_TERMINAL_VERDICTS = "ENGINEERING_LOOP_APPROVED,FINAL_APPROVED"
CODEX_ACTIONABLE_STATUSES = {
    "PLAN_READY",
    "CODEX_WORKING",
    "CODEX_PAUSED_FOR_TAKEOVER",
    "CHANGES_REQUESTED",
    "DRILL_APPROVED",
    "CANDIDATE_APPROVED",
    "FORMAL_APPROVED",
    "PHASE_APPROVED",
}


def find_dual_loop_scripts() -> Path:
    """Locate the codex-antigravity-dual-loop scripts directory."""
    candidates: list[Path] = []
    env_dir = os.environ.get("DUAL_LOOP_SKILL_DIR")
    if env_dir:
        candidates.append(Path(env_dir).expanduser() / "scripts")
    here = Path(__file__).resolve()
    skills_root = here.parents[2]
    candidates.extend([
        skills_root / "codex-antigravity-dual-loop" / "scripts",
        Path.home() / ".gemini" / "config" / "skills" / "codex-antigravity-dual-loop" / "scripts",
        Path.home() / ".agents" / "skills" / "codex-antigravity-dual-loop" / "scripts",
        Path.home() / ".codex" / "skills" / "codex-antigravity-dual-loop" / "scripts",
    ])
    for cand in candidates:
        if (cand / "handoff_ctl.py").is_file():
            return cand.resolve()
    raise FileNotFoundError(
        "Cannot find codex-antigravity-dual-loop/scripts/handoff_ctl.py. "
        "Set DUAL_LOOP_SKILL_DIR or install codex-antigravity-dual-loop."
    )


def run_cmd(cmd: list[str], *, cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    """Run a command and capture UTF-8 output."""
    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )
    if check and proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        raise RuntimeError(f"Command failed ({' '.join(cmd)}): {msg}")
    return proc


def run_handoff(scripts_dir: Path, handoff_dir: Path, subargs: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    """Invoke handoff_ctl.py against a specific mailbox directory."""
    cmd = [sys.executable, "-B", str(scripts_dir / "handoff_ctl.py"), "--handoff-dir", str(handoff_dir), *subargs]
    return run_cmd(cmd, check=check)


def git_output(repo: Path, args: list[str]) -> str:
    """Return stripped stdout from a git command in repo."""
    return run_cmd(["git", "-C", str(repo), *args]).stdout.strip()


def resolve_config_path(explicit: Path | None = None, start: Path | None = None) -> Path:
    """Locate .dual-loop/orch.json from cwd or git common root across worktrees."""
    if explicit is not None:
        cfg_path = explicit.expanduser().resolve()
        if not cfg_path.is_file():
            raise FileNotFoundError(f"Orchestrator config not found: {cfg_path}")
        return cfg_path

    cur = (start or Path.cwd()).resolve()
    candidates: list[Path] = []
    top_proc = run_cmd(["git", "-C", str(cur), "rev-parse", "--show-toplevel"], check=False)
    if top_proc.returncode == 0 and top_proc.stdout.strip():
        candidates.append(Path(top_proc.stdout.strip()).resolve() / CONFIG_REL_PATH)
    common_proc = run_cmd(["git", "-C", str(cur), "rev-parse", "--git-common-dir"], check=False)
    if common_proc.returncode == 0 and common_proc.stdout.strip():
        common_raw = Path(common_proc.stdout.strip())
        common_dir = common_raw if common_raw.is_absolute() else (cur / common_raw)
        candidates.append(common_dir.resolve().parent / CONFIG_REL_PATH)
    candidates.append(cur / CONFIG_REL_PATH)

    for cand in candidates:
        if cand.is_file():
            return cand.resolve()
    raise FileNotFoundError(
        "No .dual-loop/orch.json found. Ask main Antigravity to confirm project paths/modules and run `orch_ctl.py bootstrap`."
    )


def load_config(explicit: Path | None = None) -> tuple[Path, dict[str, Any]]:
    """Load and parse the orchestrator configuration."""
    cfg_path = resolve_config_path(explicit)
    return cfg_path, json.loads(cfg_path.read_text(encoding="utf-8"))


def parse_modules_arg(raw: str | None) -> list[dict[str, Any]]:
    """Parse --modules-json from a JSON string or JSON file path."""
    if not raw or not raw.strip():
        return []
    text = raw.strip()
    as_path = Path(text).expanduser()
    if not text.startswith("[") and as_path.is_file():
        text = as_path.read_text(encoding="utf-8")
    data = json.loads(text)
    if not isinstance(data, list):
        raise ValueError("--modules-json must be a JSON array of module objects.")
    modules: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in data:
        if not isinstance(item, dict) or not str(item.get("name", "")).strip():
            raise ValueError("Each module entry must be an object with a non-empty 'name'.")
        name = str(item["name"]).strip()
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,48}$", name) or name == "integration":
            raise ValueError(f"Invalid module name '{name}'.")
        if name in seen:
            raise ValueError(f"Duplicate module name '{name}'.")
        seen.add(name)
        modules.append({
            "name": name,
            "branch": str(item.get("branch") or f"feat/{name}").strip(),
            "worktree_path": str(item.get("worktree_path") or "").strip(),
            "test_cmd": str(item.get("test_cmd") or "").strip(),
            "paths": [str(p) for p in (item.get("paths") or ["."])],
            "gates": str(item.get("gates") or "CANDIDATE").strip(),
        })
    return modules


def ensure_worktree(repo_root: Path, wt_path: Path, branch: str) -> None:
    """Ensure a git worktree exists at wt_path for branch."""
    if wt_path.exists():
        return
    wt_path.parent.mkdir(parents=True, exist_ok=True)
    branch_exists = run_cmd(["git", "-C", str(repo_root), "show-ref", "--verify", f"refs/heads/{branch}"], check=False).returncode == 0
    if branch_exists:
        run_cmd(["git", "-C", str(repo_root), "worktree", "add", str(wt_path), branch])
    else:
        run_cmd(["git", "-C", str(repo_root), "worktree", "add", "-b", branch, str(wt_path)])


def read_mailbox_state(handoff_dir: Path) -> dict[str, Any] | None:
    """Read handoff_state.json if initialized."""
    state_file = handoff_dir / "handoff_state.json"
    if not state_file.is_file():
        return None
    return json.loads(state_file.read_text(encoding="utf-8"))


def default_instance_id(target_name: str, explicit: str | None = None) -> str:
    """Build a deterministic host+account+target instance identifier."""
    if explicit:
        return explicit.strip()
    host = re.sub(r"[^A-Za-z0-9._-]", "-", socket.gethostname().split(".")[0])[:20] or "host"
    acct = re.sub(r"[^A-Za-z0-9._-]", "-", os.environ.get("CODEX_ACCOUNT") or os.environ.get("USER") or "acct")[:20]
    return f"{host}-{acct}-{target_name}"


def select_target(cfg: dict[str, Any], *, module: str | None, role: str | None) -> tuple[str, dict[str, Any]]:
    """Resolve target ('module' or 'integrator') from explicit flags or current working directory."""
    if role == "integrator":
        return "integrator", cfg["integration"]
    modules = {m["name"]: m for m in cfg.get("modules", [])}
    if module:
        if module not in modules:
            raise KeyError(f"Unknown module '{module}'. Available: {', '.join(modules) or '(none)'}")
        return f"module:{module}", modules[module]

    cwd = Path.cwd().resolve()
    for mod in cfg.get("modules", []):
        wt = Path(mod["worktree_path"]).resolve()
        if cwd == wt or wt in cwd.parents:
            return f"module:{mod['name']}", mod
    repo_root = Path(cfg["repo_root"]).resolve()
    if cwd == repo_root or repo_root in cwd.parents or not cfg.get("modules"):
        return "integrator", cfg["integration"]
    raise ValueError("Cannot infer module/integrator from cwd. Pass --module <name> or --role integrator.")


def extract_plan_section(plan_path: Path, section_name: str) -> str:
    """Extract the '## <section_name>' block from PLAN.md if present."""
    if not plan_path.is_file():
        return ""
    lines = plan_path.read_text(encoding="utf-8", errors="replace").splitlines()
    capture = False
    collected: list[str] = []
    heading_re = re.compile(rf"^##\s+{re.escape(section_name)}\b", re.IGNORECASE)
    for line in lines:
        if line.startswith("## "):
            if capture:
                break
            if heading_re.match(line):
                capture = True
        if capture:
            collected.append(line)
    return "\n".join(collected).strip()


def cmd_bootstrap(args: argparse.Namespace) -> int:
    """Initialize project config, optional worktrees, module mailboxes, and integration mailbox."""
    repo_root = args.repo.expanduser().resolve()
    handoff_root = args.handoff_root.expanduser().resolve()
    if not repo_root.is_dir():
        raise FileNotFoundError(f"Repository directory does not exist: {repo_root}")
    if handoff_root == repo_root or repo_root in handoff_root.parents:
        raise ValueError("handoff-root must be outside repo_root.")

    project_name = (args.project_name or repo_root.name).strip()
    worktree_root = (args.worktree_root.expanduser().resolve() if args.worktree_root else repo_root.parent / f"{repo_root.name}-wt")
    plan_path = (args.plan_path.expanduser().resolve() if args.plan_path else repo_root / PLAN_REL_PATH)
    modules = parse_modules_arg(args.modules_json)
    scripts_dir = find_dual_loop_scripts()

    for mod in modules:
        wt_path = Path(mod["worktree_path"]).expanduser().resolve() if mod["worktree_path"] else (worktree_root / mod["name"]).resolve()
        mod["worktree_path"] = str(wt_path)
        mod["handoff_dir"] = str((handoff_root / mod["name"]).resolve())
        if args.create_worktrees:
            ensure_worktree(repo_root, wt_path, mod["branch"])
        term = MODULE_TERMINAL_VERDICT if mod["gates"] == "CANDIDATE" else INTEGRATION_TERMINAL_VERDICTS
        init_args = [
            "init", "--project-name", f"{project_name}:{mod['name']}",
            "--plan-path", str(plan_path), "--phases", "MAIN",
            "--gates", mod["gates"], "--terminal-verdicts", term,
        ]
        if args.allow_non_git:
            init_args.append("--allow-non-git")
        if args.force:
            init_args.append("--force")
        run_handoff(scripts_dir, Path(mod["handoff_dir"]), init_args)

    integ_dir = (handoff_root / "integration").resolve()
    integ_branch = args.integration_branch or git_output(repo_root, ["rev-parse", "--abbrev-ref", "HEAD"])
    integ_init = [
        "init", "--project-name", project_name,
        "--plan-path", str(plan_path), "--phases", "MAIN",
        "--gates", args.integration_gates, "--terminal-verdicts", INTEGRATION_TERMINAL_VERDICTS,
    ]
    if args.allow_non_git:
        integ_init.append("--allow-non-git")
    if args.force:
        integ_init.append("--force")
    run_handoff(scripts_dir, integ_dir, integ_init)

    if args.write_plan and not plan_path.exists():
        plan_lines = [f"# {project_name} Plan", ""]
        for mod in modules:
            plan_lines.extend([
                f"## {mod['name']}",
                f"- Branch: `{mod['branch']}`",
                f"- Scope: <define files/requirements for {mod['name']}>",
                f"- Verification: `{mod['test_cmd'] or '<add test command>'}`",
                "",
            ])
        plan_lines.extend([
            "## integration",
            f"- Branch: `{integ_branch}`",
            "- Scope: Merge approved module commits and verify end-to-end tests.",
            "",
        ])
        plan_path.parent.mkdir(parents=True, exist_ok=True)
        plan_path.write_text("\n".join(plan_lines), encoding="utf-8")

    cfg = {
        "schema_version": "1.0",
        "project_name": project_name,
        "repo_root": str(repo_root),
        "handoff_root": str(handoff_root),
        "plan_path": str(plan_path),
        "modules": modules,
        "integration": {
            "name": "integration",
            "branch": integ_branch,
            "worktree_path": str(repo_root),
            "handoff_dir": str(integ_dir),
            "test_cmd": args.integration_test_cmd or "",
            "paths": ["."],
            "gates": args.integration_gates,
        },
    }
    cfg_path = repo_root / CONFIG_REL_PATH
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "config_path": str(cfg_path), "modules": len(modules), "integration_handoff": str(integ_dir)}, ensure_ascii=False, indent=2))
    return 0


def build_summary_data(cfg: dict[str, Any]) -> dict[str, Any]:
    """Collect module and integration mailbox summaries."""
    mod_rows: list[dict[str, Any]] = []
    all_approved = True
    for mod in cfg.get("modules", []):
        st = read_mailbox_state(Path(mod["handoff_dir"]))
        status = st.get("status") if st else "MISSING"
        approved = status in {MODULE_TERMINAL_VERDICT, "FINAL_APPROVED", "ENGINEERING_LOOP_APPROVED"}
        if not approved:
            all_approved = False
        rev = (st or {}).get("agy_review") or {}
        mod_rows.append({
            "name": mod["name"],
            "branch": mod["branch"],
            "worktree_path": mod["worktree_path"],
            "handoff_dir": mod["handoff_dir"],
            "status": status,
            "active_owner": (st or {}).get("active_owner"),
            "active_instance_id": (st or {}).get("active_instance_id"),
            "rework_round": (st or {}).get("rework_round", 0),
            "approved": approved,
            "approved_commit_sha": rev.get("reviewed_commit_sha") if approved else None,
        })
    integ = cfg["integration"]
    integ_st = read_mailbox_state(Path(integ["handoff_dir"]))
    return {
        "project_name": cfg.get("project_name"),
        "repo_root": cfg.get("repo_root"),
        "plan_path": cfg.get("plan_path"),
        "all_modules_approved": all_approved,
        "modules": mod_rows,
        "integration": {
            "branch": integ["branch"],
            "worktree_path": integ["worktree_path"],
            "handoff_dir": integ["handoff_dir"],
            "status": integ_st.get("status") if integ_st else "MISSING",
            "gate": integ_st.get("gate") if integ_st else None,
            "active_owner": integ_st.get("active_owner") if integ_st else None,
            "active_instance_id": integ_st.get("active_instance_id") if integ_st else None,
        },
    }


def cmd_summary(args: argparse.Namespace) -> int:
    """Print unified status across all modules and integration."""
    _, cfg = load_config(args.config)
    print(json.dumps(build_summary_data(cfg), ensure_ascii=False, indent=2))
    return 0


def cmd_resume(args: argparse.Namespace) -> int:
    """Resume or claim the target mailbox without pasting parameters."""
    _, cfg = load_config(args.config)
    scripts_dir = find_dual_loop_scripts()
    label, target = select_target(cfg, module=args.module, role=args.role)
    handoff_dir = Path(target["handoff_dir"])
    state = read_mailbox_state(handoff_dir)
    if state is None:
        raise FileNotFoundError(f"Mailbox not initialized: {handoff_dir}")

    section_key = target["name"]
    plan_excerpt = extract_plan_section(Path(cfg["plan_path"]), section_key)
    instance_id = default_instance_id(target["name"], args.instance_id)

    status = state.get("status")
    owner = state.get("active_owner")
    prev_holder = state.get("active_instance_id")
    claimed = False
    if owner == "CODEX" and status in CODEX_ACTIONABLE_STATUSES:
        claim_args = ["claim", "--instance-id", instance_id]
        if prev_holder and prev_holder != instance_id:
            if status == "CODEX_PAUSED_FOR_TAKEOVER" or args.takeover:
                claim_args.extend(["--takeover", "--stale-sec", str(args.stale_sec)])
        if args.note:
            claim_args.extend(["--note", args.note])
        proc = run_handoff(scripts_dir, handoff_dir, claim_args, check=False)
        if proc.returncode != 0:
            sys.stderr.write(proc.stderr)
            return proc.returncode
        state = json.loads(proc.stdout)
        claimed = True

    out: dict[str, Any] = {
        "target": label,
        "claimed": claimed,
        "instance_id": instance_id,
        "worktree_path": target["worktree_path"],
        "handoff_dir": str(handoff_dir),
        "branch": target.get("branch"),
        "test_cmd": target.get("test_cmd"),
        "phase": state.get("phase"),
        "gate": state.get("gate"),
        "status": state.get("status"),
        "active_owner": state.get("active_owner"),
        "active_lease_id": state.get("active_lease_id"),
        "rework_round": state.get("rework_round", 0),
        "last_review": state.get("agy_review"),
        "plan_excerpt": plan_excerpt,
    }
    if label == "integrator":
        out["modules_overview"] = build_summary_data(cfg)["modules"]
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_pause(args: argparse.Namespace) -> int:
    """Pause the current active Codex lease so another account can take over immediately."""
    _, cfg = load_config(args.config)
    scripts_dir = find_dual_loop_scripts()
    _, target = select_target(cfg, module=args.module, role=args.role)
    handoff_dir = Path(target["handoff_dir"])
    state = read_mailbox_state(handoff_dir)
    if not state or not state.get("active_lease_id"):
        raise RuntimeError("No active lease to pause.")
    proc = run_handoff(
        scripts_dir,
        handoff_dir,
        ["heartbeat", "--lease-id", state["active_lease_id"], "--pause-for-takeover", "--note", args.note],
        check=False,
    )
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    return proc.returncode


def cmd_submit(args: argparse.Namespace) -> int:
    """Compute manifest, submit the active worktree to its mailbox, and optionally wait."""
    _, cfg = load_config(args.config)
    scripts_dir = find_dual_loop_scripts()
    _, target = select_target(cfg, module=args.module, role=args.role)
    handoff_dir = Path(target["handoff_dir"])
    wt = Path(target["worktree_path"]).resolve()
    state = read_mailbox_state(handoff_dir)
    if not state or not state.get("active_lease_id"):
        raise RuntimeError("No active lease found. Run `orch_ctl.py resume` first.")

    lease_id = state["active_lease_id"]
    commit_sha = args.commit or git_output(wt, ["rev-parse", "HEAD"])
    tree_sha = git_output(wt, ["rev-parse", f"{commit_sha}^{{tree}}"])
    branch = git_output(wt, ["rev-parse", "--abbrev-ref", "HEAD"])

    rel_paths = [str((wt / p).resolve()) for p in (target.get("paths") or ["."])]
    manifest_out = handoff_dir / "manifest.json"
    manifest_proc = run_cmd([
        sys.executable, "-B", str(scripts_dir / "compute_manifest_sha256.py"),
        "--paths", *rel_paths, "--commit", commit_sha, "--label", target["name"],
        "--out", str(manifest_out), "--json",
    ])
    digest = json.loads(manifest_proc.stdout)["release_manifest_sha256"]

    sub_args = [
        "submit",
        "--phase", state["phase"],
        "--gate", args.gate or state["gate"],
        "--lease-id", lease_id,
        "--commit", commit_sha,
        "--tree-sha", tree_sha,
        "--release-manifest-sha256", digest,
        "--workspace", str(wt),
        "--branch", branch,
        "--summary", args.summary,
    ]
    if args.receipt:
        sub_args.extend(["--receipt", args.receipt])
    if args.git_tag:
        sub_args.extend(["--git-tag", args.git_tag])
    if args.push_status:
        sub_args.extend(["--push-status", args.push_status])
    if args.formal_url:
        sub_args.extend(["--formal-url", args.formal_url])

    sub_proc = run_handoff(scripts_dir, handoff_dir, sub_args, check=False)
    if sub_proc.returncode != 0:
        sys.stderr.write(sub_proc.stderr)
        return sub_proc.returncode
    print(sub_proc.stdout)

    if args.wait:
        wait_proc = run_cmd([
            sys.executable, "-B", str(scripts_dir / "wait_for_agy_review.py"),
            "--handoff-dir", str(handoff_dir),
            "--lease-id", lease_id,
            "--expected-commit", commit_sha,
            "--expected-manifest", digest,
        ], check=False)
        sys.stdout.write(wait_proc.stdout)
        sys.stderr.write(wait_proc.stderr)
        return wait_proc.returncode
    return 0


def parse_agy_check_output(stdout: str) -> tuple[str | None, dict[str, Any]]:
    """Parse ACTION=... header and optional JSON/key=value fields from agy-check output."""
    text = stdout.strip()
    if not text:
        return None, {}
    lines = text.splitlines()
    first = lines[0]
    action_match = re.match(r"^ACTION=([A-Z0-9_]+)\b", first)
    action = action_match.group(1) if action_match else None
    rest = "\n".join(lines[1:]).strip()
    payload: dict[str, Any] = {}
    if rest.startswith("{"):
        payload = json.loads(rest)
    else:
        for k, v in re.findall(r"(\w+)=([^\s]+)", first):
            if k != "ACTION":
                payload[k] = v
    return action, payload


def cmd_patrol(args: argparse.Namespace) -> int:
    """Run agy-check across every module mailbox and the integration mailbox."""
    _, cfg = load_config(args.config)
    scripts_dir = find_dual_loop_scripts()
    targets = [*cfg.get("modules", []), cfg["integration"]]
    results: list[dict[str, Any]] = []
    review_queue: list[str] = []
    terminal_stop = False

    for tgt in targets:
        hdir = Path(tgt["handoff_dir"])
        proc = run_handoff(scripts_dir, hdir, ["agy-check"], check=False)
        action, payload = parse_agy_check_output(proc.stdout)
        if action == "REVIEW_REQUIRED":
            review_queue.append(tgt["name"])
        if tgt["name"] == "integration" and action == "TERMINAL_STOP":
            terminal_stop = True
        results.append({
            "name": tgt["name"],
            "handoff_dir": str(hdir),
            "worktree_path": tgt["worktree_path"],
            "test_cmd": tgt.get("test_cmd", ""),
            "action": action,
            "status": payload.get("status"),
            "phase": payload.get("phase"),
            "gate": payload.get("gate"),
        })

    summary = build_summary_data(cfg)
    print(json.dumps({
        "project_name": cfg.get("project_name"),
        "review_required": review_queue,
        "all_modules_approved": summary["all_modules_approved"],
        "integration_terminal_stop": terminal_stop,
        "mailboxes": results,
    }, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generic Mode A multi-account/multi-module dual-loop orchestrator.")
    parser.add_argument("--config", type=Path, default=None, help="Explicit path to .dual-loop/orch.json.")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", type=Path, default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_boot = sub.add_parser("bootstrap", parents=[common])
    p_boot.add_argument("--repo", type=Path, required=True)
    p_boot.add_argument("--handoff-root", type=Path, required=True)
    p_boot.add_argument("--project-name", default="")
    p_boot.add_argument("--worktree-root", type=Path, default=None)
    p_boot.add_argument("--plan-path", type=Path, default=None)
    p_boot.add_argument("--modules-json", default="[]")
    p_boot.add_argument("--integration-branch", default="")
    p_boot.add_argument("--integration-gates", default="CANDIDATE,TAG_AND_PUSH")
    p_boot.add_argument("--integration-test-cmd", default="")
    p_boot.add_argument("--create-worktrees", action="store_true")
    p_boot.add_argument("--write-plan", action="store_true")
    p_boot.add_argument("--allow-non-git", action="store_true")
    p_boot.add_argument("--force", action="store_true")

    sub.add_parser("summary", parents=[common])

    for name in ("resume", "pause"):
        p = sub.add_parser(name, parents=[common])
        p.add_argument("--module", default=None)
        p.add_argument("--role", choices=("module", "integrator"), default=None)
        p.add_argument("--note", default="")
        if name == "resume":
            p.add_argument("--instance-id", default=None)
            p.add_argument("--takeover", action="store_true")
            p.add_argument("--stale-sec", type=int, default=1200)

    p_sub = sub.add_parser("submit", parents=[common])
    p_sub.add_argument("--module", default=None)
    p_sub.add_argument("--role", choices=("module", "integrator"), default=None)
    p_sub.add_argument("--gate", default=None)
    p_sub.add_argument("--commit", default="")
    p_sub.add_argument("--receipt", default="")
    p_sub.add_argument("--git-tag", default="")
    p_sub.add_argument("--push-status", default=None)
    p_sub.add_argument("--formal-url", default="")
    p_sub.add_argument("--summary", required=True)
    p_sub.add_argument("--wait", action="store_true")

    sub.add_parser("patrol", parents=[common])
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    handlers = {
        "bootstrap": cmd_bootstrap,
        "summary": cmd_summary,
        "resume": cmd_resume,
        "pause": cmd_pause,
        "submit": cmd_submit,
        "patrol": cmd_patrol,
    }
    return handlers[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
