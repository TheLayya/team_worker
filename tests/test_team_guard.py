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
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
GUARD = REPO_ROOT / "hooks" / "team_guard.py"
INSTALLER = REPO_ROOT / "scripts" / "install_hooks.py"
VERIFY_READY = REPO_ROOT / "scripts" / "verify_ready.py"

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


def _init_git_repo(repo: pathlib.Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    for args in (
        ["init"],
        ["config", "user.name", "Test User"],
        ["config", "user.email", "test@example.com"],
    ):
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr


def _git(repo: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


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
        env["TEAM_GUARD_TELEMETRY"] = "off"
        env.pop("TEAM_GUARD_EVENTS_FILE", None)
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

    def test_v21_non_orca_machine_and_project_context_injection(self):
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
                (repo / "AGENTS.md").write_text("Build: pytest -q\nCache: .pytest_cache disabled\n", encoding="utf-8")
                (repo / "PRODUCT-STATUS.md").write_text("| Feature | Status |\n| Login | Done |\n", encoding="utf-8")
                (repo / "app.py").write_text("def handle_request():\n    return 1\n", encoding="utf-8")
                (repo / "lib.rs").write_text("pub fn compute_route() -> i32 { 1 }\n", encoding="utf-8")

                env_extra = {"TEAM_GUARD_CONFIG": str(cfg_path)}
                for stem in ("claude-session", "codex-session"):
                    rc, out, dt = self.run_wrapper(stem, {"cwd": str(repo)}, env_extra)
                    self.assertEqual(rc, 0, out)
                    ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"]
                    self.assertIn("[TEAM-GUARD]", ctx)
                    self.assertIn("[PROJECT-AGENTS]", ctx)
                    self.assertIn("Build: pytest -q", ctx)
                    self.assertIn("[PRODUCT-STATUS]", ctx)
                    self.assertIn("| Login | Done |", ctx)
                    self.assertIn("[CODEBASE-MAP]", ctx)
                    self.assertIn("handle_request", ctx)
                    self.assertIn("compute_route", ctx)
                    self.assertNotIn("orca", ctx.lower())
                    self.assertNotIn("worker-start", ctx.lower())
                    self.assertNotIn("Bot 家目录", ctx)
                    self.assertLess(dt, 1000.0)

                rc_a, out_a, dt_a = self.run_wrapper(
                    "agy-session",
                    {"workspacePaths": [str(repo)], "cwd": str(repo)},
                    env_extra,
                )
                self.assertEqual(rc_a, 0, out_a)
                msg = json.loads(out_a)["injectSteps"][0]["systemMessage"]["systemMessage"]
                self.assertIn("[TEAM-GUARD]", msg)
                self.assertIn("[PROJECT-AGENTS]", msg)
                self.assertIn("[PRODUCT-STATUS]", msg)
                self.assertIn("compute_route", msg)
                self.assertNotIn("orca", msg.lower())
                self.assertNotIn("worker-start", msg.lower())
                self.assertNotIn("Bot 家目录", msg)
                self.assertLess(dt_a, 1000.0)

    def test_v21_dynamic_controller_and_anti_tech_debt_needs_you(self):
            with tempfile.TemporaryDirectory() as td:
                home = pathlib.Path(td)
                (home / ".claude").mkdir()
                lead_dir = home / ".orca" / "bots" / "lead-boss"
                worker_dir = home / ".orca" / "bots" / "worker-alpha"
                lead_dir.mkdir(parents=True)
                worker_dir.mkdir(parents=True)
                (lead_dir / "SOUL.md").write_text("# Team Lead\nRole: controller\n", encoding="utf-8")
                (worker_dir / "SOUL.md").write_text("# Worker\nRole: backend\n", encoding="utf-8")

                rc, res, err = _run_installer(
                    ["--apply", "--home", str(home), "--hosts", "claude", "--json"]
                )
                self.assertEqual(rc, 0, err)
                self.assertTrue(res["orca_detected"])
                self.assertEqual(res["controller_bots"], ["lead-boss"])
                cfg_file = pathlib.Path(res["config_path"])

                for cfg_target in (str(cfg_file), str(home / "missing_config.json")):
                    env_extra = {"TEAM_GUARD_CONFIG": cfg_target}
                    # Engineer bot blocked on worker-start
                    self.assert_claude_codex_deny(
                        "claude-pretool",
                        {
                            "cwd": str(worker_dir),
                            "tool_name": "Bash",
                            "tool_input": {"command": "orca orchestration worker-start --repo demo --spec x"},
                        },
                        "套娃",
                        env_extra,
                    )
                    self.assert_agy_deny(
                        {
                            "cwd": str(worker_dir),
                            "toolCall": {"name": "run_command", "args": {"CommandLine": "orca orchestration worker-start --spec x"}},
                        },
                        "套娃",
                        env_extra,
                    )
                    # Controller allowed on worker-start, but blocked on pushing internal tech-debt Needs you
                    self.assert_agy_allow(
                        {
                            "cwd": str(lead_dir),
                            "toolCall": {"name": "run_command", "args": {"CommandLine": "orca orchestration worker-start --spec x"}},
                        },
                        env_extra,
                    )
                    self.assert_agy_deny(
                        {
                            "cwd": str(lead_dir),
                            "toolCall": {
                                "name": "run_command",
                                "args": {"CommandLine": 'orca bot item set 99 --status needs-you --ask "这几个问题先修哪波？"'},
                            },
                        },
                        "自主决策",
                        env_extra,
                    )
                    # Business scope Needs you allowed
                    self.assert_agy_allow(
                        {
                            "cwd": str(lead_dir),
                            "toolCall": {
                                "name": "run_command",
                                "args": {"CommandLine": 'orca bot item set 99 --status needs-you --ask "主站生产域名启用哪一个？"'},
                            },
                        },
                        env_extra,
                    )

    def test_v21_installer_apply_idempotent_uninstall_windows_and_posix(self):
            for target_os, ext in (("windows", ".cmd"), ("posix", ".sh")):
                with self.subTest(target_os=target_os):
                    with tempfile.TemporaryDirectory() as td:
                        home = pathlib.Path(td)
                        (home / ".claude").mkdir()
                        (home / ".codex").mkdir()
                        (home / ".gemini" / "config").mkdir(parents=True)

                        claude_p = home / ".claude" / "settings.json"
                        codex_p = home / ".codex" / "hooks.json"
                        agy_p = home / ".gemini" / "config" / "hooks.json"

                        claude_p.write_text(
                            json.dumps(
                                {
                                    "theme": "dark",
                                    "hooks": {
                                        "PreToolUse": [
                                            {"matcher": "*", "hooks": [{"type": "command", "command": "/opt/orca/pre"}]}
                                        ],
                                        "PostToolUse": [
                                            {"matcher": "*", "hooks": [{"type": "command", "command": "/opt/orca/post"}]}
                                        ],
                                    },
                                },
                                indent=2,
                            ),
                            encoding="utf-8",
                        )
                        codex_p.write_text(
                            json.dumps(
                                {
                                    "hooks": {
                                        "PreToolUse": [{"hooks": [{"type": "command", "command": "/opt/orca/codex-pre"}]}],
                                        "PostToolUse": [{"hooks": [{"type": "command", "command": "/opt/orca/codex-post"}]}],
                                    }
                                },
                                indent=2,
                            ),
                            encoding="utf-8",
                        )
                        agy_p.write_text(
                            json.dumps(
                                {
                                    "orca-status": {
                                        "PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": "/opt/orca/agy-pre"}]}],
                                        "PostToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": "/opt/orca/agy-post"}]}],
                                    }
                                },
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

                        # Idempotent second apply
                        rc2, r2, err2 = _run_installer(["--apply", *common])
                        self.assertEqual(rc2, 0, err2)
                        for h in ("claude", "codex", "antigravity"):
                            self.assertFalse(r2["hosts"][h]["changed"])

                        rc_chk, r_chk, err_chk = _run_installer(["--check", *common])
                        self.assertEqual(rc_chk, 0, err_chk)
                        self.assertTrue(r_chk["all_installed"])

                        c_data = json.loads(claude_p.read_text(encoding="utf-8"))
                        self.assertEqual(len(c_data["hooks"]["PreToolUse"]), 2)
                        self.assertEqual(len(c_data["hooks"]["PostToolUse"]), 2)
                        x_data = json.loads(codex_p.read_text(encoding="utf-8"))
                        self.assertEqual(len(x_data["hooks"]["PreToolUse"]), 2)
                        self.assertEqual(len(x_data["hooks"]["PostToolUse"]), 2)
                        a_data = json.loads(agy_p.read_text(encoding="utf-8"))
                        self.assertIn("orca-status", a_data)
                        self.assertEqual(set(a_data["team-guard"].keys()), {"PreToolUse", "PostToolUse", "SessionStart"})

                        # Uninstall keeps original PreToolUse and PostToolUse intact
                        rc_u, r_u, err_u = _run_installer(["--uninstall", *common])
                        self.assertEqual(rc_u, 0, err_u)
                        self.assertEqual(len(r_u["removed_wrappers"]), 11)

                        c_after = json.loads(claude_p.read_text(encoding="utf-8"))
                        self.assertEqual(len(c_after["hooks"]["PreToolUse"]), 1)
                        self.assertEqual(len(c_after["hooks"]["PostToolUse"]), 1)
                        self.assertNotIn("SessionStart", c_after["hooks"])
                        x_after = json.loads(codex_p.read_text(encoding="utf-8"))
                        self.assertEqual(len(x_after["hooks"]["PreToolUse"]), 1)
                        self.assertEqual(len(x_after["hooks"]["PostToolUse"]), 1)
                        a_after = json.loads(agy_p.read_text(encoding="utf-8"))
                        self.assertIn("orca-status", a_after)
                        self.assertNotIn("team-guard", a_after)

    def test_v21_git_commit_hard_gate_syntax_mojibake_conflicts_and_bundle_sync(self):
            with tempfile.TemporaryDirectory() as td:
                repo = pathlib.Path(td) / "demo-repo"
                _init_git_repo(repo)
                (repo / "backend" / "static" / "console").mkdir(parents=True)
                (repo / "frontend" / "src").mkdir(parents=True)
                (repo / "backend" / "static" / "console" / "index.js").write_text("console.log(1);\n", encoding="utf-8")
                (repo / "frontend" / "src" / "App.tsx").write_text("export const App = () => null;\n", encoding="utf-8")
                _git(repo, "add", ".")
                _git(repo, "commit", "-m", "init")

                # (a) Python SyntaxError
                (repo / "broken.py").write_text("def broken(:\n    pass\n", encoding="utf-8")
                _git(repo, "add", "broken.py")
                self.assert_claude_codex_deny(
                    "claude-pretool",
                    {"cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": 'git commit -m "wip"'}},
                    "语法错误",
                )
                self.assert_agy_deny(
                    {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": f'git -C "{repo}" commit -m "wip"'}}},
                    "语法错误",
                )
                _git(repo, "reset", "HEAD", "--", "broken.py")
                (repo / "broken.py").unlink()

                # (b) Conflict markers
                (repo / "notes.md").write_text("<<<<<<< HEAD\nours\n=======\ntheirs\n>>>>>>> branch\n", encoding="utf-8")
                _git(repo, "add", "notes.md")
                self.assert_claude_codex_deny(
                    "codex-pretool",
                    {"cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": 'git commit -m "wip"'}},
                    "冲突标记",
                )
                _git(repo, "reset", "HEAD", "--", "notes.md")
                (repo / "notes.md").unlink()

                # (c) CJK mojibake
                (repo / "ui_msg.py").write_text('MSG = "提示???错误"\n', encoding="utf-8")  # team-guard: allow-mojibake
                _git(repo, "add", "ui_msg.py")
                self.assert_agy_deny(
                    {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": 'git commit -m "wip"'}}},
                    "乱码",
                )
                _git(repo, "reset", "HEAD", "--", "ui_msg.py")
                (repo / "ui_msg.py").unlink()

                # (d) Frontend source edited while tracked static bundle omitted
                (repo / "frontend" / "src" / "App.tsx").write_text("export const App = () => 1;\n", encoding="utf-8")
                _git(repo, "add", "frontend/src/App.tsx")
                self.assert_claude_codex_deny(
                    "claude-pretool",
                    {"cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": 'git commit -m "fe only"'}},
                    "静态构建产物未同步",
                )
                # Clean bypass still works
                rc_b, out_b, _ = self.run_wrapper(
                    "claude-pretool",
                    {"cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": 'git commit -m "fe only"'}},
                    {"TEAM_GUARD": "off"},
                )
                self.assertEqual((rc_b, out_b), (0, ""))

                # Also updating static bundle + valid py passes gate
                (repo / "backend" / "static" / "console" / "index.js").write_text("console.log(2);\n", encoding="utf-8")
                (repo / "clean.py").write_text('MSG = "正常中文"\n', encoding="utf-8")
                _git(repo, "add", ".")
                self.assert_claude_codex_allow(
                    "claude-pretool",
                    {"cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": 'git commit -m "valid"'}},
                )
                self.assert_agy_allow(
                    {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": 'git commit --dry-run'}}}
                )

    def test_v21_posttool_autofix_and_mojibake_alert_across_three_engines(self):
            with tempfile.TemporaryDirectory() as td:
                root = pathlib.Path(td)
                py_f = root / "module_a.py"
                original_ws = "import os\nimport sys\n\n\n\ndef ok():\n    return os.name\n\n\n"
                py_f.write_text(original_ws, encoding="utf-8")

                # Clean write on Antigravity -> silent "{}" and ruff blank-lines cleaned (if ruff installed), keeping imports!
                rc_a, out_a, dt_a = self.run_wrapper(
                    "agy-posttool",
                    {"cwd": str(root), "toolCall": {"name": "write_file", "args": {"Path": str(py_f)}}},
                )
                self.assertEqual(rc_a, 0, out_a)
                self.assertEqual(json.loads(out_a), {})
                self.assertLess(dt_a, 1000.0)
                after_txt = py_f.read_text(encoding="utf-8")
                self.assertIn("import os", after_txt)
                self.assertIn("import sys", after_txt)
                if shutil.which("ruff"):
                    self.assertNotIn("\n\n\n\n", after_txt)
                    self.assertFalse(after_txt.endswith("\n\n"))

                # TEAM_GUARD_AUTOFIX=off leaves extra blank lines untouched
                py_f.write_text(original_ws, encoding="utf-8")
                rc_c, out_c, _ = self.run_wrapper(
                    "claude-posttool",
                    {"cwd": str(root), "tool_name": "Write", "tool_input": {"file_path": str(py_f)}},
                    {"TEAM_GUARD_AUTOFIX": "off"},
                )
                self.assertEqual((rc_c, out_c), (0, ""))
                self.assertEqual(py_f.read_text(encoding="utf-8"), original_ws)

                # Mojibake in non-test file triggers immediate alert matching exact host schemas
                bad_f = root / "handler.py"
                bad_f.write_text('MSG = "渠道???错误"\n', encoding="utf-8")  # team-guard: allow-mojibake
                for stem in ("claude-posttool", "codex-posttool"):
                    rc_m, out_m, _ = self.run_wrapper(
                        stem,
                        {"cwd": str(root), "tool_name": "Edit", "tool_input": {"file_path": str(bad_f)}},
                    )
                    self.assertEqual(rc_m, 0, out_m)
                    obj_m = json.loads(out_m)
                    self.assertEqual(obj_m["hookSpecificOutput"]["hookEventName"], "PostToolUse")
                    self.assertIn("乱码", obj_m["hookSpecificOutput"]["additionalContext"])

                rc_am, out_am, _ = self.run_wrapper(
                    "agy-posttool",
                    {"cwd": str(root), "toolCall": {"name": "edit_file", "args": {"TargetFile": str(bad_f)}}},
                )
                self.assertEqual(rc_am, 0, out_am)
                obj_am = json.loads(out_am)
                self.assertEqual(list(obj_am.keys()), ["overwriteResult"])
                self.assertIn("乱码", obj_am["overwriteResult"])

                # Error flag skips warning emission
                rc_err, out_err, _ = self.run_wrapper(
                    "agy-posttool",
                    {"cwd": str(root), "error": "disk full", "toolCall": {"name": "edit_file", "args": {"TargetFile": str(bad_f)}}},
                )
                self.assertEqual(rc_err, 0)
                self.assertEqual(json.loads(out_err), {})

    def test_v21_raw_db_secret_write_and_audit_rituals(self):
            with tempfile.TemporaryDirectory() as td:
                proj = pathlib.Path(td) / "demo"
                proj.mkdir()

                # Raw SQL write to secret_cipher blocked
                sql_cmd = '''sqlite3 prod.db "UPDATE commerce_payment_channels SET secret_cipher='raw'"'''
                self.assert_claude_codex_deny(
                    "claude-pretool",
                    {"cwd": str(proj), "tool_name": "Bash", "tool_input": {"command": sql_cmd}},
                    "secret_cipher",
                )
                self.assert_agy_deny(
                    {"cwd": str(proj), "toolCall": {"name": "run_command", "args": {"CommandLine": sql_cmd}}},
                    "secret_cipher",
                )
                # Read-only sqlite3 SELECT allowed
                self.assert_agy_allow(
                    {"cwd": str(proj), "toolCall": {"name": "run_command", "args": {"CommandLine": 'sqlite3 prod.db "SELECT id FROM commerce_payment_channels"'}}}
                )

                # Control char escape corruption inside orca command blocked
                ctrl_cmd = "orca bot item comment 100 --text 'hello\x08world'"
                self.assert_claude_codex_deny(
                    "codex-pretool",
                    {"cwd": str(proj), "tool_name": "Bash", "tool_input": {"command": ctrl_cmd}},
                    "--body-file",
                )
                self.assert_agy_deny(
                    {"cwd": str(proj), "toolCall": {"name": "run_command", "args": {"CommandLine": ctrl_cmd}}},
                    "--body-file",
                )

                # Existing audit rituals blocked, native tests allowed
                self.assert_claude_codex_deny(
                    "claude-pretool",
                    {"cwd": str(proj), "tool_name": "Bash", "tool_input": {"command": "python scripts/evidence_lint.py --dir foo"}},
                    "形式审计",
                )
                self.assert_agy_allow(
                    {"cwd": str(proj), "toolCall": {"name": "run_command", "args": {"CommandLine": "python -m pytest -q"}}}
                )

    def test_v21_standalone_verify_ready_cli(self):
            with tempfile.TemporaryDirectory() as td:
                repo = pathlib.Path(td) / "verify-repo"
                _init_git_repo(repo)
                (repo / "ok.py").write_text("x = 1\n", encoding="utf-8")
                _git(repo, "add", ".")
                _git(repo, "commit", "-m", "init")

                # Introduce syntax error + mojibake + audit clutter
                (repo / "bad.py").write_text("def f(:\n", encoding="utf-8")
                (repo / "text.md").write_text("中文???乱码\n", encoding="utf-8")  # team-guard: allow-mojibake
                (repo / "SHA256SUMS.txt").write_text("abc  ok.py\n", encoding="utf-8")

                r_bad = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str((REPO_ROOT / "scripts" / "verify_ready.py")), str(repo), "--json"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )
                self.assertEqual(r_bad.returncode, 1, r_bad.stdout)
                d_bad = json.loads(r_bad.stdout)
                self.assertFalse(d_bad["ok"])
                self.assertEqual(d_bad["checks"]["utf8_and_mojibake"]["status"], "failed")
                self.assertEqual(d_bad["checks"]["compile_and_lint"]["status"], "failed")
                self.assertEqual(d_bad["checks"]["audit_artifacts"]["status"], "failed")

                # Fix all and re-run -> READY rc=0
                (repo / "bad.py").write_text("def f():\n    return 1\n", encoding="utf-8")
                (repo / "text.md").write_text("正常中文\n", encoding="utf-8")
                (repo / "SHA256SUMS.txt").unlink()
                r_ok = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str((REPO_ROOT / "scripts" / "verify_ready.py")), str(repo), "--json"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )
                self.assertEqual(r_ok.returncode, 0, r_ok.stdout)
                self.assertTrue(json.loads(r_ok.stdout)["ok"])

    def test_v21_utf8_gbk_double_mojibake_blocked_in_commit_posttool_and_verify_ready(self):
            with tempfile.TemporaryDirectory() as td:
                repo = pathlib.Path(td) / "mojibake-repo"
                _init_git_repo(repo)
                readme = repo / "README.md"
                readme.write_text("# 起始说明\n", encoding="utf-8")
                _git(repo, "add", "README.md")
                _git(repo, "commit", "-m", "init")

                # Normal simplified Chinese must pass PostToolUse, PreToolUse commit, and verify_ready without false positives
                readme.write_text("# 项目说明\n\n生产环境：正常中文说明，无任何乱码。\n", encoding="utf-8")
                _git(repo, "add", "README.md")

                rc_c_ok, out_c_ok, _ = self.run_wrapper(
                    "claude-posttool",
                    {"cwd": str(repo), "tool_name": "Edit", "tool_input": {"file_path": str(readme)}},
                )
                self.assertEqual(rc_c_ok, 0)
                self.assertEqual(out_c_ok, "", out_c_ok)

                rc_a_ok, out_a_ok, _ = self.run_wrapper(
                    "agy-posttool",
                    {"cwd": str(repo), "toolCall": {"name": "edit_file", "args": {"TargetFile": str(readme)}}},
                )
                self.assertEqual(rc_a_ok, 0)
                self.assertEqual(json.loads(out_a_ok), {})

                self.assert_claude_codex_allow(
                    "claude-pretool",
                    {"cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": "git commit -m \"docs: ok\""}},
                )
                self.assert_agy_allow(
                    {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": "git commit -m \"docs: ok\""}}},
                )
                r_clean = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str((REPO_ROOT / "scripts" / "verify_ready.py")), str(repo), "--json"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )
                self.assertEqual(r_clean.returncode, 0, r_clean.stdout)
                self.assertTrue(json.loads(r_clean.stdout)["ok"])

                # UTF-8 -> GBK double-encoded mojibake must be caught in PostToolUse, git commit, and verify_ready
                readme.write_text("# production-project锛氳鍑烘兂鍋氱殑浜\n\n鏄紝涓嶅彲缂哄皯鐨勩\n", encoding="utf-8")  # team-guard: allow-mojibake
                _git(repo, "add", "README.md")

                for stem in ("claude-posttool", "codex-posttool"):
                    rc_m, out_m, _ = self.run_wrapper(
                        stem,
                        {"cwd": str(repo), "tool_name": "Edit", "tool_input": {"file_path": str(readme)}},
                    )
                    self.assertEqual(rc_m, 0, out_m)
                    obj_m = json.loads(out_m)
                    self.assertIn("乱码", obj_m["hookSpecificOutput"]["additionalContext"])

                rc_am, out_am, _ = self.run_wrapper(
                    "agy-posttool",
                    {"cwd": str(repo), "toolCall": {"name": "edit_file", "args": {"TargetFile": str(readme)}}},
                )
                self.assertEqual(rc_am, 0, out_am)
                self.assertIn("乱码", json.loads(out_am)["overwriteResult"])

                for stem in ("claude-pretool", "codex-pretool"):
                    self.assert_claude_codex_deny(
                        stem,
                        {"cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": "git commit -m \"docs: bad\""}},
                        "双重编码乱码",
                    )
                self.assert_agy_deny(
                    {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": "git commit -m \"docs: bad\""}}},
                    "双重编码乱码",
                )

                r_bad = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str((REPO_ROOT / "scripts" / "verify_ready.py")), str(repo), "--json"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )
                self.assertEqual(r_bad.returncode, 1, r_bad.stdout)
                d_bad = json.loads(r_bad.stdout)
                self.assertFalse(d_bad["ok"])
                self.assertEqual(d_bad["checks"]["utf8_and_mojibake"]["status"], "failed")

    def test_v21_destructive_git_reset_restore_blocked_on_dirty_tree_and_allowed_on_clean(self):
            with tempfile.TemporaryDirectory() as td:
                repo = pathlib.Path(td) / "dirty-repo"
                _init_git_repo(repo)
                (repo / "a.py").write_text("a = 1\n", encoding="utf-8")
                (repo / "b.py").write_text("b = 1\n", encoding="utf-8")
                _git(repo, "add", ".")
                _git(repo, "commit", "-m", "init")

                # Clean tree allows reset --hard and clean -fd
                self.assert_claude_codex_allow(
                    "claude-pretool",
                    {"cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": "git reset --hard HEAD"}},
                )
                self.assert_agy_allow(
                    {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": "git clean -fd"}}},
                )

                # Make working tree dirty (unstaged tracked + staged tracked + untracked)
                (repo / "a.py").write_text("a = 2\n", encoding="utf-8")
                (repo / "b.py").write_text("b = 2\n", encoding="utf-8")
                _git(repo, "add", "b.py")
                (repo / "tmp.txt").write_text("keep\n", encoding="utf-8")

                for bad_cmd in (
                    "git reset --hard HEAD",
                    "git checkout -- a.py",
                    "git checkout a.py",
                    "git restore a.py",
                    "git clean -fd",
                ):
                    self.assert_claude_codex_deny(
                        "claude-pretool",
                        {"cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": bad_cmd}},
                        "未提交改动",
                    )
                    self.assert_claude_codex_deny(
                        "codex-pretool",
                        {"cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": bad_cmd}},
                        "未提交改动",
                    )
                    self.assert_agy_deny(
                        {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": bad_cmd}}},
                        "未提交改动",
                    )

                # Remote -C targeting the dirty repo from another cwd also blocked
                self.assert_agy_deny(
                    {"cwd": td, "toolCall": {"name": "run_command", "args": {"CommandLine": f'git -C "{repo}" reset --hard'}}},
                    "未提交改动",
                )

                # Safe commands & bypass remain allowed on dirty tree
                for ok_cmd in (
                    "git restore --staged b.py",
                    "git reset --hard --help",
                    "git clean -nd",
                    "git checkout -b feat/safe",
                ):
                    self.assert_claude_codex_allow(
                        "claude-pretool",
                        {"cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": ok_cmd}},
                    )
                    self.assert_agy_allow(
                        {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": ok_cmd}}},
                    )

                self.assert_agy_allow(
                    {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": "git reset --hard HEAD"}}},
                    env_extra={"TEAM_GUARD": "off"},
                )

    def test_powershell_encoding_writes_blocked_and_safe_commands_allowed(self):
        with tempfile.TemporaryDirectory() as td:
            proj = pathlib.Path(td) / "ps-proj"
            proj.mkdir()

            for bad_cmd in (
                "Set-Content -Path README.md -Value 'hello'",
                "'export const x = 1;' | Out-File -FilePath web/src/App.tsx",
                "Add-Content config.json '{}'",
            ):
                self.assert_claude_codex_deny(
                    "claude-pretool",
                    {"cwd": str(proj), "tool_name": "Bash", "tool_input": {"command": bad_cmd}},
                    "Set-Content / Out-File",
                )
                self.assert_claude_codex_deny(
                    "codex-pretool",
                    {"cwd": str(proj), "tool_name": "Bash", "tool_input": {"command": bad_cmd}},
                    "Set-Content / Out-File",
                )
                self.assert_agy_deny(
                    {"cwd": str(proj), "toolCall": {"name": "run_command", "args": {"CommandLine": bad_cmd}}},
                    "Set-Content / Out-File",
                )

            for ok_cmd in (
                "Get-Help Set-Content",
                "Set-Content --help",
                "Out-File run.log",
                "python -X utf8 -c \"open('README.md', 'w', encoding='utf-8').write('ok')\"",
                'echo "Set-Content README.md"',
            ):
                self.assert_claude_codex_allow(
                    "claude-pretool",
                    {"cwd": str(proj), "tool_name": "Bash", "tool_input": {"command": ok_cmd}},
                )
                self.assert_agy_allow(
                    {"cwd": str(proj), "toolCall": {"name": "run_command", "args": {"CommandLine": ok_cmd}}},
                )

            self.assert_agy_allow(
                {"cwd": str(proj), "toolCall": {"name": "run_command", "args": {"CommandLine": "Set-Content README.md ok"}}},
                env_extra={"TEAM_GUARD": "off"},
            )

    def test_bom_and_test_file_mojibake_and_json_syntax_caught(self):
        with tempfile.TemporaryDirectory() as td:
            repo = pathlib.Path(td) / "bom-repo"
            _init_git_repo(repo)
            (repo / "tests").mkdir()
            (repo / "seed.txt").write_text("seed\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")

            # 1) UTF-8 BOM in test file caught by PostToolUse, git commit, and verify_ready
            bom_py = repo / "tests" / "test_bom.py"
            bom_py.write_bytes(b"\xef\xbb\xbfdef test_ok():\n    assert True\n")
            _git(repo, "add", "tests/test_bom.py")

            rc_pc, out_pc, _ = self.run_wrapper(
                "claude-posttool",
                {"cwd": str(repo), "tool_name": "Write", "tool_input": {"file_path": str(bom_py)}},
            )
            self.assertEqual(rc_pc, 0, out_pc)
            self.assertIn("BOM", json.loads(out_pc)["hookSpecificOutput"]["additionalContext"])

            rc_pa, out_pa, _ = self.run_wrapper(
                "agy-posttool",
                {"cwd": str(repo), "toolCall": {"name": "write_file", "args": {"Path": str(bom_py)}}},
            )
            self.assertEqual(rc_pa, 0, out_pa)
            self.assertIn("BOM", json.loads(out_pa)["overwriteResult"])

            self.assert_agy_deny(
                {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": 'git commit -m "bom"'}}},
                "BOM",
            )
            r_bom = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", str(VERIFY_READY), str(repo), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(r_bom.returncode, 1, r_bom.stdout)
            self.assertEqual(json.loads(r_bom.stdout)["checks"]["utf8_and_mojibake"]["status"], "failed")

            # 2) Test-file mojibake caught too (no blind spot), allow-mojibake annotation respected, broken JSON caught
            bom_py.unlink()
            _git(repo, "reset", "HEAD", "--", "tests/test_bom.py")

            bad_test = repo / "tests" / "ui.test.tsx"
            garbled_txt = "production-project：说出想做的事".encode("utf-8").decode("gb18030", errors="replace")
            bad_test.write_text(f'export const label = "{garbled_txt}";\n', encoding="utf-8")
            bad_json = repo / "config.json"
            bad_json.write_text('{"a": 1,}\n', encoding="utf-8")
            _git(repo, "add", ".")

            self.assert_claude_codex_deny(
                "claude-pretool",
                {"cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": 'git commit -m "test bad"'}},
                "JSON 语法错误",
            )
            self.assert_agy_deny(
                {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": 'git commit -m "test bad"'}}},
                "乱码",
            )
            r_tj = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", str(VERIFY_READY), str(repo), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(r_tj.returncode, 1, r_tj.stdout)
            d_tj = json.loads(r_tj.stdout)
            self.assertEqual(d_tj["checks"]["utf8_and_mojibake"]["status"], "failed")
            self.assertEqual(d_tj["checks"]["compile_and_lint"]["status"], "failed")

            # Allow explicit opt-out marker + valid JSON -> passes
            bad_test.write_text(f'export const label = "{garbled_txt}"; // team-guard: allow-mojibake\n', encoding="utf-8")
            bad_json.write_text('{"a": 1}\n', encoding="utf-8")
            _git(repo, "add", ".")
            self.assert_agy_allow(
                {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": 'git commit -m "ok"'}}},
            )
            r_ok = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", str(VERIFY_READY), str(repo), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(r_ok.returncode, 0, r_ok.stdout)
            self.assertTrue(json.loads(r_ok.stdout)["ok"])

    def test_git_no_verify_force_push_and_test_skip_reward_hacking_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            repo = pathlib.Path(td) / "safety-repo"
            _init_git_repo(repo)
            _git(repo, "checkout", "-b", "main")
            (repo / "tests").mkdir()
            (repo / "src").mkdir()
            (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")

            # --no-verify / -n / bare --force blocked across engines
            for bad_cmd in (
                'git commit --no-verify -m "skip"',
                'git commit -n -m "skip"',
                'git commit -an -m "skip"',
                "git push --force origin feat/demo",
                "git push -f origin feat/demo",
                "git push --force-with-lease origin main",
                "git push --force-with-lease",
            ):
                self.assert_claude_codex_deny(
                    "claude-pretool",
                    {"cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": bad_cmd}},
                    "[TEAM-GUARD]",
                )
                self.assert_agy_deny(
                    {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": bad_cmd}}},
                    "[TEAM-GUARD]",
                )

            # Quoted --no-verify inside commit message & normal commit allowed
            for ok_cmd in (
                'git commit -m "document --no-verify safeguard"',
                'git commit -am "update"',
            ):
                self.assert_agy_allow(
                    {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": ok_cmd}}},
                )

            # --force-with-lease on feature branch allowed
            _git(repo, "checkout", "-b", "feat/demo")
            self.assert_claude_codex_allow(
                "claude-pretool",
                {"cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": "git push --force-with-lease origin feat/demo"}},
            )
            self.assert_agy_allow(
                {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": "git push --force-with-lease origin feat/demo"}}},
            )

            # Adding unannotated test skip or @ts-nocheck blocked in git commit & verify_ready
            skip_marker = "@" + "pytest.mark.skip(reason='flaky')"
            nocheck_marker = "//" + " @ts-nocheck"
            (repo / "tests" / "test_hack.py").write_text(
                f"import pytest\n\n{skip_marker}\ndef test_x():\n    assert False\n",
                encoding="utf-8",
            )
            (repo / "src" / "comp.tsx").write_text(f"{nocheck_marker}\nexport const C = () => 1;\n", encoding="utf-8")
            _git(repo, "add", ".")

            self.assert_claude_codex_deny(
                "claude-pretool",
                {"cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": 'git commit -m "hack tests"'}},
                "skip",
            )
            r_int = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", str(VERIFY_READY), str(repo), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(r_int.returncode, 1, r_int.stdout)
            d_int = json.loads(r_int.stdout)
            self.assertEqual(d_int["checks"]["test_integrity"]["status"], "failed")
            self.assertEqual(len(d_int["checks"]["test_integrity"]["errors"]), 2)

            # Explicit allow-skip annotation passes test_integrity & commit gate
            (repo / "tests" / "test_hack.py").write_text(
                f"import pytest\n\n{skip_marker}  # team-guard: allow-skip\ndef test_x():\n    assert True\n",
                encoding="utf-8",
            )
            (repo / "src" / "comp.tsx").write_text(
                f"{nocheck_marker} team-guard: allow-skip\nexport const C = () => 1;\n",
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            r_int_ok = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", str(VERIFY_READY), str(repo), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(r_int_ok.returncode, 0, r_int_ok.stdout)
            self.assertEqual(json.loads(r_int_ok.stdout)["checks"]["test_integrity"]["status"], "passed")
            self.assert_agy_allow(
                {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": 'git commit -m "annotated"'}}},
            )

    def test_privacy_safe_telemetry_and_stats_cli(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = pathlib.Path(td)
            proj = td_path / "secret-proj-path"
            proj.mkdir()
            ev_file = td_path / "events.jsonl"
            bom_file = proj / "bad.md"
            bom_file.write_bytes(b"\xef\xbb\xbfhello\n")

            env_tel = {"TEAM_GUARD_TELEMETRY": "1", "TEAM_GUARD_EVENTS_FILE": str(ev_file)}
            self.run_wrapper("claude-session", {"cwd": str(proj)}, env_tel)
            self.run_wrapper("claude-pretool", {"cwd": str(proj), "tool_name": "Bash", "tool_input": {"command": "git status"}}, env_tel)
            self.run_wrapper(
                "claude-pretool",
                {"cwd": str(proj), "tool_name": "Bash", "tool_input": {"command": "Set-Content -Path secret.md -Value 'p'"}},
                env_tel,
            )
            self.run_wrapper("agy-posttool", {"cwd": str(proj), "toolCall": {"name": "write_file", "args": {"Path": str(bom_file)}}}, env_tel)
            self.run_wrapper(
                "claude-pretool",
                {"cwd": str(proj), "tool_name": "Bash", "tool_input": {"command": "git status"}},
                {**env_tel, "TEAM_GUARD": "off"},
            )

            self.assertTrue(ev_file.is_file())
            raw_log = ev_file.read_text(encoding="utf-8")
            self.assertEqual(len(raw_log.splitlines()), 5)
            # Zero privacy leakage of commands, prompts, or filesystem paths
            for sensitive in ("Set-Content", "secret.md", "secret-proj-path", "bad.md"):
                self.assertNotIn(sensitive, raw_log)

            st = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", str(GUARD), "--stats", "--file", str(ev_file), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(st.returncode, 0, st.stdout)
            report = json.loads(st.stdout)
            self.assertEqual(report["total_events"], 5)
            self.assertEqual(report["denies_by_rule"]["ps_encoding_write"], 1)
            self.assertEqual(report["warns_by_rule"]["bom"], 1)
            self.assertEqual(report["bypass_count"], 1)
            self.assertEqual(report["by_event"]["SessionStart"], 1)
            self.assertIn("p50", report["latency_ms"])

            rst = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", str(GUARD), "--stats", "--file", str(ev_file), "--reset"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(rst.returncode, 0)
            self.assertFalse(ev_file.exists())

    def test_short_ui_label_gb18030_roundtrip_mojibake_caught(self):
        with tempfile.TemporaryDirectory() as td:
            repo = pathlib.Path(td) / "ui-label-repo"
            _init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "seed.tsx").write_text("export const ok = 1;\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")

            # Short UI labels corrupted via UTF-8 -> GB18030 (zero U+FFFD, missed by static bigrams) must be caught
            target = repo / "src" / "menu.tsx"
            for orig, expected_rec in (
                ("管理后台", "管理"),
                ("个人中心", "个人"),
                ("渠道错误", "渠道"),
                ("代理分销", "代理"),
                ("登录失败", "登录"),
            ):
                corrupted = orig.encode("utf-8").decode("gb18030", errors="replace")
                target.write_text(f'export const LABEL = "{corrupted}";\n', encoding="utf-8")
                _git(repo, "add", "src/menu.tsx")

                rc_p, out_p, _ = self.run_wrapper(
                    "claude-posttool",
                    {"cwd": str(repo), "tool_name": "Edit", "tool_input": {"file_path": str(target)}},
                )
                self.assertEqual(rc_p, 0, out_p)
                ctx_p = json.loads(out_p)["hookSpecificOutput"]["additionalContext"]
                self.assertIn(expected_rec, ctx_p)

                self.assert_claude_codex_deny(
                    "claude-pretool",
                    {"cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": 'git commit -m "bad label"'}},
                    expected_rec,
                )
                self.assert_agy_deny(
                    {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": 'git commit -m "bad label"'}}},
                    expected_rec,
                )
                r_v = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(VERIFY_READY), str(repo), "--json"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )
                self.assertEqual(r_v.returncode, 1, r_v.stdout)
                d_v = json.loads(r_v.stdout)
                self.assertEqual(d_v["checks"]["utf8_and_mojibake"]["status"], "failed")
                self.assertIn(expected_rec, "\n".join(d_v["checks"]["utf8_and_mojibake"]["errors"]))

            # Clean Simplified Chinese, Traditional Chinese, and Japanese must all pass with 0 false positives
            clean_txt = (
                'export const SIMP = "管理后台、个人中心、渠道错误、代理分销、登录失败";\n'
                'export const TRAD = "管理後台、個人中心、帳戶餘額不足、登入失敗、設定已儲存";\n'
                'export const JPN = "サーバー設定とユーザー管理画面でログイン成功しました";\n'
            )
            target.write_text(clean_txt, encoding="utf-8")
            _git(repo, "add", "src/menu.tsx")
            self.assert_claude_codex_allow(
                "claude-posttool",
                {"cwd": str(repo), "tool_name": "Edit", "tool_input": {"file_path": str(target)}},
            )
            self.assert_agy_allow(
                {"cwd": str(repo), "toolCall": {"name": "run_command", "args": {"CommandLine": 'git commit -m "clean cjk"'}}},
            )
            r_ok = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", str(VERIFY_READY), str(repo), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(r_ok.returncode, 0, r_ok.stdout)
            self.assertTrue(json.loads(r_ok.stdout)["ok"])

    def test_standard_git_hooks_pre_commit_and_pre_push_with_chaining(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = pathlib.Path(td)
            home = td_path / "home"
            (home / ".claude").mkdir(parents=True)
            rc_app, res_app, err_app = _run_installer(
                ["--apply", "--home", str(home), "--hosts", "claude", "--json"]
            )
            self.assertEqual(rc_app, 0, err_app)
            gh_dir = pathlib.Path(res_app["git_hooks"]["hooks_path"])
            self.assertTrue(res_app["git_hooks"]["global_configured"], res_app)
            for h_name in ("pre-commit", "pre-push"):
                raw = (gh_dir / h_name).read_bytes()
                self.assertNotIn(b"\r", raw)

            ev_file = td_path / "git-events.jsonl"
            env_git = os.environ.copy()
            env_git["GIT_CONFIG_GLOBAL"] = str(home / ".gitconfig")
            env_git["HOME"] = str(home)
            env_git["USERPROFILE"] = str(home)
            env_git["TEAM_GUARD_TELEMETRY"] = "1"
            env_git["TEAM_GUARD_EVENTS_FILE"] = str(ev_file)
            env_git.pop("TEAM_GUARD", None)

            def _rgit(cwd: pathlib.Path, *args: str, env_override: dict | None = None) -> subprocess.CompletedProcess:
                e = env_git if env_override is None else {**env_git, **env_override}
                return subprocess.run(
                    ["git", "-C", str(cwd), *args],
                    env=e,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )

            repo = td_path / "repo"
            _init_git_repo(repo)
            _rgit(repo, "checkout", "-b", "main")
            (repo / "init.py").write_text("x = 1\n", encoding="utf-8")
            _rgit(repo, "add", "init.py")
            r_init = _rgit(repo, "commit", "-m", "init")
            self.assertEqual(r_init.returncode, 0, r_init.stderr)

            # 1) Block ???? mojibake, short UI GB18030 mojibake, BOM, SyntaxError, and unannotated test skip
            (repo / "tests").mkdir()
            skip_mark = "@" + "pytest.mark.skip(reason='x')"
            garbled_ui = "管理后台".encode("utf-8").decode("gb18030", errors="replace")
            bad_cases = [
                ("bad_q.py", 'MSG = "测试????乱码"\n'.encode("utf-8"), "乱码"),  # team-guard: allow-mojibake
                ("bad_ui.tsx", f'export const L = "{garbled_ui}";\n'.encode("utf-8"), "管理"),
                ("bad_bom.py", b"\xef\xbb\xbfy = 1\n", "BOM"),
                ("bad_syn.py", b"def f(:\n", "语法错误"),
                ("tests/test_sk.py", f"import pytest\n{skip_mark}\ndef test_s():\n    pass\n".encode("utf-8"), "skip"),
            ]
            for rel, content, needle in bad_cases:
                fp = repo / rel
                fp.write_bytes(content)
                _rgit(repo, "add", rel)
                rc_bad = _rgit(repo, "commit", "-m", f"bad {rel}")
                self.assertNotEqual(rc_bad.returncode, 0, f"Expected git pre-commit to block {rel}")
                self.assertIn(needle, rc_bad.stderr)
                _rgit(repo, "reset", "HEAD", "--", rel)
                fp.unlink()

            # 2) Clean commit succeeds and chains repo-local .git/hooks/pre-commit
            sentinel = repo / "chained.txt"
            local_pc = repo / ".git" / "hooks" / "pre-commit"
            local_pc.parent.mkdir(parents=True, exist_ok=True)
            local_pc.write_bytes(
                f'#!/bin/sh\necho ok > "{sentinel.as_posix()}"\nexit 0\n'.encode("utf-8")
            )
            os.chmod(local_pc, 0o755)
            (repo / "good.py").write_text("y = 2\n", encoding="utf-8")
            _rgit(repo, "add", "good.py")
            r_good = _rgit(repo, "commit", "-m", "good")
            self.assertEqual(r_good.returncode, 0, r_good.stderr)
            self.assertTrue(sentinel.is_file(), "Repo-local pre-commit hook was not chained")

            # Failing local hook blocks commit even on clean code
            local_pc.write_bytes(b"#!/bin/sh\necho local-fail >&2\nexit 1\n")
            os.chmod(local_pc, 0o755)
            (repo / "good2.py").write_text("z = 3\n", encoding="utf-8")
            _rgit(repo, "add", "good2.py")
            r_lfail = _rgit(repo, "commit", "-m", "good2")
            self.assertNotEqual(r_lfail.returncode, 0)
            self.assertIn("local-fail", r_lfail.stderr)
            _rgit(repo, "reset", "HEAD", "--", "good2.py")
            (repo / "good2.py").unlink()
            local_pc.unlink()

            # 3) Linked git worktree also enforces global pre-commit hook
            wt = td_path / "wt"
            r_wt_add = _rgit(repo, "worktree", "add", str(wt), "-b", "wt-feat")
            self.assertEqual(r_wt_add.returncode, 0, r_wt_add.stderr)
            (wt / "bad_wt.py").write_text('MSG = "测试????乱码"\n', encoding="utf-8")  # team-guard: allow-mojibake
            _rgit(wt, "add", "bad_wt.py")
            r_wt_bad = _rgit(wt, "commit", "-m", "wt bad")
            self.assertNotEqual(r_wt_bad.returncode, 0, r_wt_bad.stderr)
            self.assertIn("乱码", r_wt_bad.stderr)

            # TEAM_GUARD=off bypass works and telemetry records git pre-commit
            r_byp = _rgit(wt, "commit", "-m", "wt bypass", env_override={"TEAM_GUARD": "off"})
            self.assertEqual(r_byp.returncode, 0, r_byp.stderr)
            ev_rows = [json.loads(ln) for ln in ev_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertTrue(any(row["host"] == "git" and row["event"] == "pre-commit" and row["decision"] == "deny" for row in ev_rows))
            self.assertTrue(any(row["host"] == "git" and row["event"] == "pre-commit" and row["decision"] == "bypass" for row in ev_rows))

            # 4) pre-push blocks non-fast-forward force push to main, allows fast-forward main & force feature branch
            remote = td_path / "remote.git"
            remote.mkdir()
            _rgit(remote, "init", "--bare")
            _rgit(repo, "remote", "add", "origin", str(remote))
            r_ff = _rgit(repo, "push", "origin", "main")
            self.assertEqual(r_ff.returncode, 0, r_ff.stderr)

            # Amend main to create non-fast-forward history rewrite
            (repo / "amend.py").write_text("a = 1\n", encoding="utf-8")
            _rgit(repo, "add", "amend.py")
            _rgit(repo, "commit", "--amend", "-m", "rewritten main")
            r_fp_main = _rgit(repo, "push", "--force", "origin", "main")
            self.assertNotEqual(r_fp_main.returncode, 0, "Expected pre-push to block force push on main")
            self.assertIn("refs/heads/main", r_fp_main.stderr)

            # Feature branch force push allowed
            _rgit(repo, "checkout", "-b", "feat/ok")
            self.assertEqual(_rgit(repo, "push", "origin", "feat/ok").returncode, 0)
            (repo / "f2.py").write_text("f = 2\n", encoding="utf-8")
            _rgit(repo, "add", "f2.py")
            _rgit(repo, "commit", "--amend", "-m", "rewritten feat")
            r_fp_feat = _rgit(repo, "push", "--force", "origin", "feat/ok")
            self.assertEqual(r_fp_feat.returncode, 0, r_fp_feat.stderr)

            # 5) Uninstall removes git-hooks scripts and unsets core.hooksPath
            rc_un, res_un, err_un = _run_installer(
                ["--uninstall", "--home", str(home), "--hosts", "claude", "--json"]
            )
            self.assertEqual(rc_un, 0, err_un)
            self.assertEqual(len(res_un["git_hooks"]["removed_scripts"]), 2)
            self.assertFalse((gh_dir / "pre-commit").exists())
            r_chk_hp = subprocess.run(
                ["git", "config", "--global", "--get", "core.hooksPath"],
                env=env_git,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(r_chk_hp.returncode, 0)

    def test_codex_approval_honest_check_and_error_swallowing_warn(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = pathlib.Path(td)
            home = td_path / "home"
            codex_dir = home / ".codex"
            codex_dir.mkdir(parents=True)
            cfg_p = codex_dir / "hooks.json"
            existing = {
                "hooks": {
                    ev: [{"hooks": [{"type": "command", "command": "/opt/existing-hook", "timeout": 10}]}]
                    for ev in ("SessionStart", "PreToolUse", "PostToolUse", "SubagentStart")
                }
            }
            cfg_p.write_text(json.dumps(existing, indent=2), encoding="utf-8")
            toml_p = codex_dir / "config.toml"
            cfg_posix = cfg_p.as_posix()
            base_toml = "[hooks.state]\n\n" + "\n".join(
                f"[hooks.state.'{cfg_posix}:{ev}:0:0']\nenabled = true\n"
                for ev in ("session_start", "pre_tool_use", "post_tool_use", "subagent_start")
            )
            toml_p.write_text(base_toml, encoding="utf-8")

            rc_a, _, err_a = _run_installer(
                ["--apply", "--home", str(home), "--hosts", "codex", "--no-git-hooks", "--json"]
            )
            self.assertEqual(rc_a, 0, err_a)
            rc_c1, res_c1, _ = _run_installer(
                ["--check", "--home", str(home), "--hosts", "codex", "--no-git-hooks", "--json"]
            )
            self.assertEqual(rc_c1, 0)
            self.assertFalse(res_c1["hosts"]["codex"]["approved_in_config"])
            self.assertEqual(len(res_c1["hosts"]["codex"]["unapproved_events"]), 4)
            self.assertTrue(res_c1["warnings"])

            # Approve the :1:0 team-guard entries -> approved_in_config becomes True
            approved_toml = base_toml + "\n" + "\n".join(
                f"[hooks.state.'{cfg_posix}:{ev}:1:0']\nenabled = true\n"
                for ev in ("session_start", "pre_tool_use", "post_tool_use", "subagent_start")
            )
            toml_p.write_text(approved_toml, encoding="utf-8")
            rc_c2, res_c2, _ = _run_installer(
                ["--check", "--home", str(home), "--hosts", "codex", "--no-git-hooks", "--json"]
            )
            self.assertEqual(rc_c2, 0)
            self.assertTrue(res_c2["hosts"]["codex"]["approved_in_config"])
            self.assertEqual(res_c2["hosts"]["codex"]["unapproved_events"], [])
            self.assertEqual(res_c2["warnings"], [])

            # verify_ready check #7 error_swallowing_risks (non-blocking warn)
            repo = td_path / "swallow-repo"
            _init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "app.tsx").write_text("export function f() { return 1; }\n", encoding="utf-8")
            (repo / "src" / "a.py").write_text("def g():\n    return 1\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")

            (repo / "src" / "app.tsx").write_text("export function f() { try { return 1; } catch (e) {} }\n", encoding="utf-8")
            (repo / "src" / "a.py").write_text("def g():\n    try:\n        return 1\n    except: pass\n", encoding="utf-8")
            _git(repo, "add", ".")

            r_w = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", str(VERIFY_READY), str(repo), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(r_w.returncode, 0, r_w.stdout)
            d_w = json.loads(r_w.stdout)
            self.assertTrue(d_w["ok"])
            self.assertEqual(d_w["checks"]["error_swallowing_risks"]["status"], "warn")
            self.assertEqual(len(d_w["checks"]["error_swallowing_risks"]["warnings"]), 2)

            (repo / "src" / "app.tsx").write_text(
                "export function f() { try { return 1; } catch (e) {} } // team-guard: allow-empty-catch\n",
                encoding="utf-8",
            )
            (repo / "src" / "a.py").write_text(
                "def g():\n    try:\n        return 1\n    except: pass  # team-guard: allow-empty-catch\n",
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            r_p = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", str(VERIFY_READY), str(repo), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(r_p.returncode, 0, r_p.stdout)
            self.assertEqual(json.loads(r_p.stdout)["checks"]["error_swallowing_risks"]["status"], "passed")

    def test_fake_exclusion_list_blocked_and_assertion_retention_warn(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("team_guard_excl_test", GUARD)
        guard_mod = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(guard_mod)
        with tempfile.TemporaryDirectory() as td:
            repo = pathlib.Path(td) / "excl-repo"
            _init_git_repo(repo)
            (repo / "tests").mkdir()
            (repo / "src").mkdir()
            test_file = repo / "tests" / "test_guard.py"
            test_file.write_text(
                "EXCLUSIONS = {\n"
                "    'legacy/old.py',\n"
                "}\n\n"
                "def test_ok():\n"
                "    assert 1 == 1\n",
                encoding="utf-8",
            )
            (repo / "src" / "app.py").write_text(
                "EXCLUSIONS = {\n"
                "    'demo.py',\n"
                "}\n",
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            r_init = _git(repo, "commit", "--no-verify", "-m", "init")
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)

            # 1) Adding a real module into test EXCLUSIONS must be blocked by both team_guard and verify_ready
            test_file.write_text(
                "EXCLUSIONS = {\n"
                "    'legacy/old.py',\n"
                "    'services/new_billing.py',\n"
                "}\n\n"
                "def test_ok():\n"
                "    assert 1 == 1\n",
                encoding="utf-8",
            )
            # Non-test file adding to EXCLUSIONS must NOT false-positive
            (repo / "src" / "app.py").write_text(
                "EXCLUSIONS = {\n"
                "    'demo.py',\n"
                "    'demo2.py',\n"
                "}\n",
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            err = guard_mod._check_staged_commit(repo)
            self.assertIsNotNone(err)
            self.assertIn("排除/豁免名单", err)
            self.assertNotIn("src/app.py", err)

            r_vr = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", str(VERIFY_READY), str(repo), "--json"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(r_vr.returncode, 1, r_vr.stdout)
            d_vr = json.loads(r_vr.stdout)
            self.assertEqual(d_vr["checks"]["test_integrity"]["status"], "failed")
            self.assertTrue(any("exclusion-list" in e for e in d_vr["checks"]["test_integrity"]["errors"]))

            # 2) Single-line EXCLUSIONS.add(...) must also be blocked
            test_file.write_text(
                "EXCLUSIONS = {\n"
                "    'legacy/old.py',\n"
                "}\n"
                "EXCLUSIONS.add('services/sneaky.py')\n\n"  # team-guard: allow-exclusion
                "def test_ok():\n"
                "    assert 1 == 1\n",
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            err_mut = guard_mod._check_staged_commit(repo)
            self.assertIsNotNone(err_mut)
            self.assertIn("排除/豁免名单", err_mut)

            # 3) Explicit exemption allows exclusion entry
            test_file.write_text(
                "EXCLUSIONS = {\n"
                "    'legacy/old.py',\n"
                "    'services/approved.py',  # team-guard: allow-exclusion\n"
                "}\n\n"
                "def test_ok():\n"
                "    assert 1 == 1\n",
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            self.assertIsNone(guard_mod._check_staged_commit(repo))

            # 4) Assertion retention non-blocking warn when assertions are removed with 0 added
            test_file.write_text(
                "EXCLUSIONS = {\n"
                "    'legacy/old.py',\n"
                "    'services/approved.py',  # team-guard: allow-exclusion\n"
                "}\n\n"
                "def test_ok():\n"
                "    pass\n",
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            r_warn = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", str(VERIFY_READY), str(repo), "--json"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(r_warn.returncode, 0, r_warn.stdout)
            d_warn = json.loads(r_warn.stdout)
            self.assertTrue(d_warn["ok"])
            self.assertEqual(d_warn["checks"]["assertion_retention"]["status"], "warn")
            self.assertEqual(len(d_warn["checks"]["assertion_retention"]["warnings"]), 1)

            # 5) Explicit allow-assert-drop silences the warning
            test_file.write_text(
                "EXCLUSIONS = {\n"
                "    'legacy/old.py',\n"
                "    'services/approved.py',  # team-guard: allow-exclusion\n"
                "}\n\n"
                "def test_ok():  # team-guard: allow-assert-drop\n"
                "    pass\n",
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            r_ok = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", str(VERIFY_READY), str(repo), "--json"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(r_ok.returncode, 0, r_ok.stdout)
            self.assertEqual(json.loads(r_ok.stdout)["checks"]["assertion_retention"]["status"], "passed")

    def test_session_start_multi_stack_and_solutions_discovery(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("team_guard_ctx_test", GUARD)
        guard_mod = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(guard_mod)
        with tempfile.TemporaryDirectory() as td:
            repo = pathlib.Path(td) / "poly-repo"
            _init_git_repo(repo)
            (repo / "backend").mkdir()
            (repo / "web").mkdir()
            (repo / "docs" / "solutions").mkdir(parents=True)
            (repo / "backend" / "go.mod").write_text("module example.com/demo\n", encoding="utf-8")
            (repo / "web" / "package.json").write_text('{"name":"demo-web"}\n', encoding="utf-8")
            (repo / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
            (repo / "AGENTS.md").write_text("# Agents\nrun native tests\n", encoding="utf-8")
            (repo / "docs" / "solutions" / "2026-12-19-range-fix.md").write_text(
                "# Media Range 206 Proxy Fix\n\n- symptom: black screen\n",
                encoding="utf-8",
            )
            ctx = guard_mod._load_project_context(str(repo))
            self.assertIn("[PROJECT-STACK]", ctx)
            self.assertIn("go", ctx)
            self.assertIn("node-js-ts", ctx)
            self.assertIn("docker", ctx)
            self.assertIn("[PROJECT-SOLUTIONS]", ctx)
            self.assertIn("2026-12-19-range-fix.md: Media Range 206 Proxy Fix", ctx)
            self.assertIn("[PROJECT-AGENTS]", ctx)

            # Empty repo without stacks or solutions must return empty without error
            empty = pathlib.Path(td) / "empty-repo"
            _init_git_repo(empty)
            self.assertEqual(guard_mod._load_project_context(str(empty)), "")

if __name__ == "__main__":
    unittest.main(verbosity=2)
