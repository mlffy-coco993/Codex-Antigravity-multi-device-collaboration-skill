#!/usr/bin/env python3
"""Regression tests for dual-loop-orchestrator orch_ctl.py."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import orch_ctl  # noqa: E402


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        text=True,
        capture_output=True,
    ).stdout.strip()


def init_sample_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "user.name", "Test User")
    (repo / "README.md").write_text("# Sample Repo\n", encoding="utf-8")
    (repo / "src" / "auth").mkdir(parents=True)
    (repo / "src" / "auth" / "mod.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "src" / "ui").mkdir(parents=True)
    (repo / "src" / "ui" / "view.py").write_text("VIEW = 1\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "initial commit")


class OrchCtlTests(unittest.TestCase):
    def run_orch(self, *args: str, cwd: Path, env_extra: dict[str, str] | None = None) -> dict:
        env = os.environ.copy()
        if env_extra:
            env.update(env_extra)
        proc = subprocess.run(
            [sys.executable, "-B", str(Path(orch_ctl.__file__).resolve()), *args],
            cwd=str(cwd),
            env=env,
            text=True,
            capture_output=True,
        )
        if proc.returncode != 0:
            self.fail(f"orch_ctl failed ({proc.returncode}): stdout={proc.stdout}\nstderr={proc.stderr}")
        return json.loads(proc.stdout)

    def test_multi_module_bootstrap_relay_submit_and_patrol(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            handoffs = root / "handoffs"
            init_sample_repo(repo)

            modules = json.dumps([
                {"name": "auth", "branch": "feat/auth", "test_cmd": "echo ok-auth", "paths": ["src/auth"]},
                {"name": "ui", "branch": "feat/ui", "test_cmd": "echo ok-ui", "paths": ["src/ui"]},
            ])
            boot = self.run_orch(
                "bootstrap",
                "--repo", str(repo),
                "--handoff-root", str(handoffs),
                "--modules-json", modules,
                "--integration-gates", "CANDIDATE",
                "--create-worktrees",
                "--write-plan",
                cwd=root,
            )
            self.assertTrue(boot["ok"])
            self.assertEqual(boot["modules"], 2)
            cfg = json.loads((repo / ".dual-loop" / "orch.json").read_text(encoding="utf-8"))
            auth_wt = Path(cfg["modules"][0]["worktree_path"])
            ui_wt = Path(cfg["modules"][1]["worktree_path"])
            self.assertTrue((auth_wt / "src" / "auth" / "mod.py").is_file())
            self.assertTrue((ui_wt / "src" / "ui" / "view.py").is_file())

            # Account 1 resumes inside auth worktree (uncommitted orch.json is still found via git common dir)
            res1 = self.run_orch("resume", cwd=auth_wt, env_extra={"CODEX_ACCOUNT": "acct1"})
            self.assertEqual(res1["target"], "module:auth")
            self.assertTrue(res1["claimed"])
            self.assertIn("## auth", res1["plan_excerpt"])
            lease1 = res1["active_lease_id"]

            # Account 1 pauses and Account 2 seamlessly takes over
            pause_res = self.run_orch("pause", "--note", "quota switch", cwd=auth_wt, env_extra={"CODEX_ACCOUNT": "acct1"})
            self.assertEqual(pause_res["status"], "CODEX_PAUSED_FOR_TAKEOVER")

            res2 = self.run_orch("resume", cwd=auth_wt, env_extra={"CODEX_ACCOUNT": "acct2"})
            self.assertTrue(res2["claimed"])
            self.assertNotEqual(res2["active_lease_id"], lease1)
            self.assertIn("acct2", res2["instance_id"])

            # Make module commits and submit both
            (auth_wt / "src" / "auth" / "mod.py").write_text("VALUE = 2\n", encoding="utf-8")
            git(auth_wt, "add", ".")
            git(auth_wt, "commit", "-m", "auth change")
            sub_auth = self.run_orch("submit", "--summary", "auth ready", cwd=auth_wt, env_extra={"CODEX_ACCOUNT": "acct2"})
            self.assertEqual(sub_auth["status"], "READY_FOR_CANDIDATE_REVIEW")

            res_ui = self.run_orch("resume", cwd=ui_wt, env_extra={"CODEX_ACCOUNT": "acct3"})
            self.assertEqual(res_ui["target"], "module:ui")
            (ui_wt / "src" / "ui" / "view.py").write_text("VIEW = 2\n", encoding="utf-8")
            git(ui_wt, "add", ".")
            git(ui_wt, "commit", "-m", "ui change")
            self.run_orch("submit", "--summary", "ui ready", cwd=ui_wt, env_extra={"CODEX_ACCOUNT": "acct3"})

            patrol1 = self.run_orch("patrol", cwd=repo)
            self.assertEqual(patrol1["review_required"], ["auth", "ui"])
            self.assertFalse(patrol1["all_modules_approved"])

            # Antigravity reviews and approves both 1-gate modules
            scripts_dir = orch_ctl.find_dual_loop_scripts()
            for mod in cfg["modules"]:
                hdir = Path(mod["handoff_dir"])
                st = json.loads((hdir / "handoff_state.json").read_text(encoding="utf-8"))
                sub = st["codex_submission"]
                orch_ctl.run_handoff(scripts_dir, hdir, ["agy-begin-review"])
                orch_ctl.run_handoff(
                    scripts_dir,
                    hdir,
                    [
                        "agy-verdict",
                        "--outcome", "MODULE_APPROVED",
                        "--reviewed-commit", sub["commit_sha"],
                        "--approved-tree-sha", sub["tree_sha"],
                        "--release-manifest-sha256", sub["release_manifest_sha256"],
                        "--summary", f"{mod['name']} approved",
                    ],
                )

            patrol2 = self.run_orch("patrol", cwd=repo)
            self.assertTrue(patrol2["all_modules_approved"])
            self.assertEqual(patrol2["review_required"], [])

            integ_resume = self.run_orch("resume", "--role", "integrator", cwd=repo, env_extra={"CODEX_ACCOUNT": "host"})
            self.assertEqual(integ_resume["target"], "integrator")
            self.assertEqual(len(integ_resume["modules_overview"]), 2)
            self.assertTrue(all(m["approved"] and m["approved_commit_sha"] for m in integ_resume["modules_overview"]))

    def test_single_track_relay_without_modules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "solo"
            handoffs = root / "solo-handoffs"
            init_sample_repo(repo)
            self.run_orch(
                "bootstrap",
                "--repo", str(repo),
                "--handoff-root", str(handoffs),
                "--integration-gates", "CANDIDATE",
                cwd=root,
            )
            res = self.run_orch("resume", cwd=repo, env_extra={"CODEX_ACCOUNT": "laptop1"})
            self.assertEqual(res["target"], "integrator")
            self.assertTrue(res["claimed"])
            self.run_orch("pause", "--note", "switch pc", cwd=repo, env_extra={"CODEX_ACCOUNT": "laptop1"})
            res2 = self.run_orch("resume", cwd=repo, env_extra={"CODEX_ACCOUNT": "desktop2"})
            self.assertTrue(res2["claimed"])
            self.assertIn("desktop2", res2["instance_id"])


if __name__ == "__main__":
    unittest.main()
