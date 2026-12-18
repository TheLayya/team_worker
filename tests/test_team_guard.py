"""Repo-local, cross-platform, fully isolated end-to-end tests for team-guard.

Locates the shipped ``hooks/team_guard.py`` and ``scripts/install_hooks.py`` from
``REPO_ROOT`` (the directory that contains ``tests/``) and generates every wrapper
inside a ``tempfile.TemporaryDirectory()`` via ``install_hooks.py --apply --home``.
Nothing here touches a real ``~/.agents/team-guard``, ``~/.claude``, ``~/.codex``
or ``~/.gemini``.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
GUARD = REPO_ROOT / "hooks" / "team_guard.py"
INSTALLER = REPO_ROOT / "scripts" / "install_hooks.py"

CLAUDE_HOOK = "/opt/hosts/claude-hook"
CODEX_HOOK = "/opt/hosts/codex-hook"
AGY_NS = "host-status"
AGY_HOOK = "/opt/hosts/agy-hook"


def _wrapper_ext() -> str:
    return ".cmd" if os.name == "nt" else ".sh"


def _make_host_dirs(home: pathlib.Path) -> None:
    (home / ".claude").mkdir(parents=True, exist_ok=True)
    (home / ".codex").mkdir(parents=True, exist_ok=True)
    (home / ".gemini" / "config").mkdir(parents=True, exist_ok=True)


def _run_installer(args: list[str]) -> tuple[int, dict, str]:
    proc = subprocess.run(
        [sys.executable, "-I", "-S", "-X", "utf8", "-B", str(INSTALLER), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=40,
    )
    parsed = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {}
    return proc.returncode, parsed, proc.stderr.strip()


class TeamGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._td = tempfile.TemporaryDirectory(prefix="team-guard-test-")
        home = pathlib.Path(cls._td.name) / "home"
        _make_host_dirs(home)
        lead = home / ".orca" / "bots" / "lead-boss"
        worker = home / ".orca" / "bots" / "worker-alpha"
        lead.mkdir(parents=True)
        worker.mkdir(parents=True)
        (lead / "SOUL.md").write_text("# Team Lead\nRole: controller\n", encoding="utf-8")
        (worker / "SOUL.md").write_text("# Worker\nRole: backend\n", encoding="utf-8")

        rc, res, err = _run_installer(["--apply", "--home", str(home), "--json"])
        assert rc == 0, f"installer apply failed: {err}"
        assert res.get("wrappers"), "installer produced no wrappers"

        cls.home = home
        cls.lead = lead
        cls.worker = worker
        cls.apply_res = res
        cls.install = pathlib.Path(res["install_dir"])
        cls.cfg = pathlib.Path(res["config_path"])

    @classmethod
    def tearDownClass(cls) -> None:
        cls._td.cleanup()

    # ── helpers ──────────────────────────────────────────────
    def run_wrapper(
        self, stem: str, payload: dict, env_extra: dict | None = None
    ) -> tuple[int, str, float]:
        wrapper = self.install / f"{stem}{_wrapper_ext()}"
        env = os.environ.copy()
        env.pop("TEAM_GUARD", None)
        env.pop("TEAM_GUARD_CONFIG", None)
        if env_extra:
            for k, v in env_extra.items():
                if v is None:
                    env.pop(k, None)
                else:
                    env[k] = v
        cmd = ["cmd.exe", "/d", "/c", str(wrapper)] if os.name == "nt" else [str(wrapper)]
        started = time.perf_counter()
        proc = subprocess.run(
            cmd,
            input=json.dumps(payload, ensure_ascii=False),
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=15,
        )
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        return proc.returncode, proc.stdout.strip(), elapsed_ms

    def assert_claude_codex_deny(
        self, stem: str, payload: dict, needle: str = "", env_extra: dict | None = None
    ) -> None:
        rc, out, _ = self.run_wrapper(stem, payload, env_extra)
        self.assertEqual(rc, 0, out)
        obj = json.loads(out)
        hso = obj["hookSpecificOutput"]
        self.assertEqual(hso["hookEventName"], "PreToolUse")
        self.assertEqual(hso["permissionDecision"], "deny")
        if needle:
            self.assertIn(needle, hso["permissionDecisionReason"])

    def assert_claude_codex_allow(
        self, stem: str, payload: dict, env_extra: dict | None = None
    ) -> None:
        rc, out, _ = self.run_wrapper(stem, payload, env_extra)
        self.assertEqual(rc, 0, out)
        self.assertEqual(out, "", f"Expected silent allow, got: {out}")

    def assert_agy_deny(self, payload: dict, needle: str = "", env_extra: dict | None = None) -> None:
        rc, out, _ = self.run_wrapper("agy-pretool", payload, env_extra)
        self.assertEqual(rc, 0, out)
        obj = json.loads(out)
        self.assertEqual(obj["decision"], "deny")
        if needle:
            self.assertIn(needle, obj["reason"])

    def assert_agy_allow(self, payload: dict, env_extra: dict | None = None) -> None:
        rc, out, _ = self.run_wrapper("agy-pretool", payload, env_extra)
        self.assertEqual(rc, 0, out)
        obj = json.loads(out)
        self.assertEqual(obj["decision"], "allow")

    # ── 1. zero machine hardcoding ───────────────────────────
    def test_zero_machine_hardcoding(self):
        forbidden = (
            "administrator",
            "bot-4", "bot-5", "bot-6", "bot-7", "bot-8", "bot-9",
            "devops-sre",
            "项目构建skill",
            "team_worker",
            "c:\\",
            "f:\\",
            "appdata/local/temp",
        )
        for path in (GUARD, INSTALLER):
            content = path.read_text(encoding="utf-8").lower()
            hits = [tok for tok in forbidden if tok in content]
            self.assertEqual(hits, [], f"Hardcoded tokens found in {path.name}: {hits}")

    # ── 2. non-engineer machine never mentions the bot platform ──
    def test_non_orca_machine_has_zero_orca_mentions(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = pathlib.Path(td)
            cfg_path = td_path / "non_orca_config.json"
            cfg_path.write_text(
                json.dumps({"orca_detected": False, "controller_bots": []}),
                encoding="utf-8",
            )
            repo = td_path / "generic-app"
            repo.mkdir()
            (repo / ".git").mkdir()
            (repo / "app.py").write_text("def handle_request():\n    return 1\n", encoding="utf-8")
            (repo / "lib.rs").write_text("pub fn compute_route() -> i32 { 1 }\n", encoding="utf-8")

            env_extra = {"TEAM_GUARD_CONFIG": str(cfg_path)}
            for stem in ("claude-session", "codex-session"):
                rc, out, _ = self.run_wrapper(stem, {"cwd": str(repo)}, env_extra)
                self.assertEqual(rc, 0, out)
                ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"]
                self.assertIn("[TEAM-GUARD]", ctx)
                self.assertIn("[CODEBASE-MAP]", ctx)
                self.assertIn("handle_request", ctx)
                self.assertIn("compute_route", ctx)
                self.assertNotIn("orca", ctx.lower())
                self.assertNotIn("worker-start", ctx.lower())
                self.assertNotIn("Bot 家目录", ctx)

            rc_a, out_a, _ = self.run_wrapper(
                "agy-session",
                {"workspacePaths": [str(repo)], "cwd": str(repo)},
                env_extra,
            )
            self.assertEqual(rc_a, 0, out_a)
            msg = json.loads(out_a)["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertIn("[TEAM-GUARD]", msg)
            self.assertIn("compute_route", msg)
            self.assertNotIn("orca", msg.lower())
            self.assertNotIn("worker-start", msg.lower())
            self.assertNotIn("Bot 家目录", msg)

    # ── 3. arbitrary bot names are detected dynamically ──────
    def test_dynamic_controller_detection_with_arbitrary_bot_names(self):
        self.assertTrue(self.apply_res["orca_detected"])
        self.assertEqual(self.apply_res["controller_bots"], ["lead-boss"])
        self.assertTrue(self.cfg.is_file())

        for cfg_target in (str(self.cfg), str(self.home / "missing_config.json")):
            env_extra = {"TEAM_GUARD_CONFIG": cfg_target}

            for stem in ("claude-pretool", "codex-pretool"):
                self.assert_claude_codex_deny(
                    stem,
                    {
                        "cwd": str(self.worker),
                        "tool_name": "Bash",
                        "tool_input": {"command": "orca orchestration worker-start --repo demo --spec x"},
                    },
                    "套娃",
                    env_extra,
                )
                self.assert_claude_codex_deny(
                    stem,
                    {
                        "cwd": str(self.worker),
                        "tool_name": "Write",
                        "tool_input": {"file_path": str(self.worker / "handoff-draft.txt")},
                    },
                    "根目录",
                    env_extra,
                )
            self.assert_agy_deny(
                {
                    "workspacePaths": [str(self.worker)],
                    "cwd": str(self.worker),
                    "toolCall": {"name": "run_command", "args": {"CommandLine": "orca orchestration worker-start --spec x"}},
                },
                "套娃",
                env_extra,
            )
            self.assert_agy_deny(
                {
                    "cwd": str(self.worker),
                    "toolCall": {"name": "write_file", "args": {"Path": str(self.worker / "notes-draft.md")}},
                },
                "根目录",
                env_extra,
            )

            # The declared controller may dispatch; search/--help stay allowed in a worker.
            self.assert_agy_allow(
                {
                    "cwd": str(self.lead),
                    "toolCall": {"name": "run_command", "args": {"CommandLine": "orca orchestration worker-start --spec x"}},
                },
                env_extra,
            )
            self.assert_claude_codex_allow(
                "claude-pretool",
                {
                    "cwd": str(self.worker),
                    "tool_name": "Bash",
                    "tool_input": {"command": "rg 'orca orchestration worker-start' docs/"},
                },
                env_extra,
            )
            self.assert_claude_codex_allow(
                "codex-pretool",
                {
                    "cwd": str(self.worker),
                    "tool_name": "Bash",
                    "tool_input": {"command": "orca orchestration worker-start --help"},
                },
                env_extra,
            )

    # ── 4. installer is idempotent and reversible on both OS styles ──
    def test_installer_apply_idempotent_uninstall_windows_and_posix(self):
        for target_os, ext in (("windows", ".cmd"), ("posix", ".sh")):
            with self.subTest(target_os=target_os):
                with tempfile.TemporaryDirectory() as td:
                    home = pathlib.Path(td)
                    _make_host_dirs(home)
                    claude_p = home / ".claude" / "settings.json"
                    codex_p = home / ".codex" / "hooks.json"
                    agy_p = home / ".gemini" / "config" / "hooks.json"

                    claude_p.write_text(
                        json.dumps(
                            {"theme": "dark", "hooks": {"PreToolUse": [
                                {"matcher": "*", "hooks": [{"type": "command", "command": CLAUDE_HOOK}]}
                            ]}},
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
                    codex_p.write_text(
                        json.dumps(
                            {"hooks": {"PreToolUse": [
                                {"hooks": [{"type": "command", "command": CODEX_HOOK}]}
                            ]}},
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
                    agy_p.write_text(
                        json.dumps(
                            {AGY_NS: {"PreToolUse": [
                                {"matcher": "*", "hooks": [{"type": "command", "command": AGY_HOOK}]}
                            ]}},
                            indent=2,
                        ),
                        encoding="utf-8",
                    )

                    common = ["--home", str(home), "--os", target_os, "--json"]
                    rc1, r1, err1 = _run_installer(["--apply", *common])
                    self.assertEqual(rc1, 0, err1)
                    self.assertEqual(len(r1["wrappers"]), 11)
                    for w in r1["wrappers"]:
                        self.assertTrue(w.endswith(ext), w)
                        self.assertTrue(pathlib.Path(w).is_file())
                    if target_os == "posix" and os.name != "nt":
                        for w in r1["wrappers"]:
                            self.assertTrue(os.access(w, os.X_OK))

                    rc2, r2, err2 = _run_installer(["--apply", *common])
                    self.assertEqual(rc2, 0, err2)
                    for h in ("claude", "codex", "antigravity"):
                        self.assertFalse(r2["hosts"][h]["changed"])

                    rc_chk, r_chk, err_chk = _run_installer(["--check", *common])
                    self.assertEqual(rc_chk, 0, err_chk)
                    self.assertTrue(r_chk["all_installed"])

                    c_data = json.loads(claude_p.read_text(encoding="utf-8"))
                    self.assertEqual(c_data["theme"], "dark")
                    self.assertEqual(len(c_data["hooks"]["PreToolUse"]), 2)
                    x_data = json.loads(codex_p.read_text(encoding="utf-8"))
                    self.assertEqual(len(x_data["hooks"]["PreToolUse"]), 2)
                    a_data = json.loads(agy_p.read_text(encoding="utf-8"))
                    self.assertIn(AGY_NS, a_data)
                    self.assertIn("team-guard", a_data)

                    rc_u, r_u, err_u = _run_installer(["--uninstall", *common])
                    self.assertEqual(rc_u, 0, err_u)
                    self.assertEqual(len(r_u["removed_wrappers"]), 11)

                    c_after = json.loads(claude_p.read_text(encoding="utf-8"))
                    self.assertEqual(len(c_after["hooks"]["PreToolUse"]), 1)
                    self.assertEqual(c_after["hooks"]["PreToolUse"][0]["hooks"][0]["command"], CLAUDE_HOOK)
                    self.assertNotIn("SessionStart", c_after["hooks"])
                    x_after = json.loads(codex_p.read_text(encoding="utf-8"))
                    self.assertEqual(len(x_after["hooks"]["PreToolUse"]), 1)
                    a_after = json.loads(agy_p.read_text(encoding="utf-8"))
                    self.assertIn(AGY_NS, a_after)
                    self.assertNotIn("team-guard", a_after)

    # ── 5. block audit rituals, allow native / structural tests ──
    def test_block_audit_ritual_commands_and_allow_native_and_structural_skill_tests(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = pathlib.Path(td)
            proj_dir = td_path / "sample-project"
            proj_dir.mkdir()
            skill_dir = td_path / "generic-skill-layout"
            (skill_dir / "tests").mkdir(parents=True)
            (skill_dir / "tests" / "test_dispatch_check.py").write_text("# test\n", encoding="utf-8")

            for cmd in (
                "python -X utf8 scripts/evidence_lint.py --dir foo",
                "python scripts/dispatch_check.py --scopes brief.md",
                "bash run dispatch brief.md",
                "run.cmd dispatch brief.md",
                "sha256sum backend/*.py > SHA256SUMS",
            ):
                self.assert_claude_codex_deny(
                    "claude-pretool",
                    {"cwd": str(proj_dir), "tool_name": "Bash", "tool_input": {"command": cmd}},
                    "形式审计",
                )
                self.assert_agy_deny(
                    {"cwd": str(proj_dir), "toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
                    "形式审计",
                )

            for ok_cmd in (
                "python -X utf8 -B -m pytest tests/ -q",
                "go test ./...",
                "npm test",
                "cargo test",
                "sha256sum backend/app.py",
            ):
                self.assert_claude_codex_allow(
                    "claude-pretool",
                    {"cwd": str(proj_dir), "tool_name": "Bash", "tool_input": {"command": ok_cmd}},
                )
                self.assert_agy_allow(
                    {"cwd": str(proj_dir), "toolCall": {"name": "run_command", "args": {"CommandLine": ok_cmd}}}
                )

            for test_cmd in (
                "python -X utf8 -B -m pytest tests/test_dispatch_check.py -q",
                "bash run test",
            ):
                self.assert_claude_codex_allow(
                    "claude-pretool",
                    {"cwd": str(skill_dir), "tool_name": "Bash", "tool_input": {"command": test_cmd}},
                )

    # ── 6. block audit writes / bot-root drafts, allow code/temp/memory ──
    def test_block_audit_writes_and_bot_root_drafts_and_allow_temp_and_memory(self):
        base = pathlib.Path(os.path.abspath(os.sep))
        proj_dir = base / "nonexistent-item1095-project"
        bot_dir = proj_dir / ".orca" / "bots" / "any-bot"

        for bad_path in (
            str(proj_dir / "SHA256SUMS.txt"),
            str(proj_dir / "docs" / "reports" / "round-12.md"),
            str(proj_dir / "evidence" / "item-1" / "REPORT-1.md"),
            str(proj_dir / "STATUS-20261217.md"),
            str(bot_dir / "handoff-draft.txt"),
            str(bot_dir / "summary.md"),
        ):
            with self.subTest(bad_path=bad_path):
                self.assert_claude_codex_deny(
                    "claude-pretool",
                    {"cwd": str(proj_dir), "tool_name": "Write", "tool_input": {"file_path": bad_path}},
                )
                self.assert_agy_deny(
                    {"cwd": str(proj_dir), "toolCall": {"name": "write_file", "args": {"Path": bad_path}}}
                )

        self.assert_claude_codex_allow(
            "codex-pretool",
            {"cwd": str(proj_dir), "tool_name": "Edit", "tool_input": {"file_path": str(proj_dir / "backend" / "app.py")}},
        )
        self.assert_claude_codex_allow(
            "claude-pretool",
            {"cwd": str(proj_dir), "tool_name": "Read", "tool_input": {"file_path": str(proj_dir / "SHA256SUMS")}},
        )
        self.assert_agy_allow(
            {"cwd": str(bot_dir), "toolCall": {"name": "write_file", "args": {"Path": str(bot_dir / "SOUL.md")}}}
        )
        self.assert_agy_allow(
            {"cwd": str(bot_dir), "toolCall": {"name": "write_file", "args": {"Path": str(bot_dir / "memory" / "notes.md")}}}
        )
        self.assert_claude_codex_allow(
            "claude-pretool",
            {
                "cwd": str(proj_dir),
                "tool_name": "Write",
                "tool_input": {"file_path": os.path.join(tempfile.gettempdir(), "scratch", "REPORT-1.md")},
            },
        )
        self.assert_claude_codex_allow(
            "claude-pretool",
            {"cwd": str(proj_dir), "tool_name": "Write", "tool_input": {"file_path": "/tmp/scratch/REPORT-1.md"}},
        )

    # ── 7. bypass switch + session/subagent schemas + latency ──
    def test_bypass_switch_and_session_subagent_schemas_and_latency(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = pathlib.Path(td)
            bot_dir = td_path / ".orca" / "bots" / "custom-worker"
            bot_dir.mkdir(parents=True)
            (bot_dir / "SOUL.md").write_text("# Worker\nRole: qa\n", encoding="utf-8")

            rc, out, _ = self.run_wrapper(
                "claude-pretool",
                {
                    "cwd": str(bot_dir),
                    "tool_name": "Bash",
                    "tool_input": {"command": "orca orchestration worker-start --repo demo"},
                },
                {"TEAM_GUARD": "off", "TEAM_GUARD_CONFIG": str(td_path / "missing.json")},
            )
            self.assertEqual((rc, out), (0, ""))

            rc2, out2, _ = self.run_wrapper(
                "agy-pretool",
                {"cwd": str(bot_dir), "toolCall": {"name": "run_command", "args": {"CommandLine": "orca orchestration worker-start"}}},
                {"TEAM_GUARD": "off", "TEAM_GUARD_CONFIG": str(td_path / "missing.json")},
            )
            self.assertEqual(rc2, 0)
            self.assertEqual(json.loads(out2), {"decision": "allow"})

            repo = td_path / "repo"
            (repo / ".git").mkdir(parents=True)
            (repo / "app.py").write_text("def handle_request():\n    return 1\nclass Service:\n    pass\n", encoding="utf-8")

            for stem, ev in (
                ("claude-session", "SessionStart"),
                ("claude-subagent", "SubagentStart"),
                ("codex-session", "SessionStart"),
                ("codex-subagent", "SubagentStart"),
            ):
                rc_s, out_s, dt = self.run_wrapper(stem, {"cwd": str(repo)})
                self.assertEqual(rc_s, 0, out_s)
                obj = json.loads(out_s)
                self.assertEqual(obj["hookSpecificOutput"]["hookEventName"], ev)
                ctx = obj["hookSpecificOutput"]["additionalContext"]
                self.assertIn("[TEAM-GUARD]", ctx)
                self.assertIn("[CODEBASE-MAP]", ctx)
                self.assertIn("handle_request", ctx)
                self.assertLess(dt, 1000.0)

            rc_a, out_a, dt_a = self.run_wrapper("agy-session", {"workspacePaths": [str(repo)], "cwd": str(repo)})
            self.assertEqual(rc_a, 0, out_a)
            msg = json.loads(out_a)["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertIn("[TEAM-GUARD]", msg)
            self.assertIn("handle_request", msg)
            self.assertLess(dt_a, 1000.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)