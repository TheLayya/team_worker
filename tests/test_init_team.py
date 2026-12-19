#!/usr/bin/env python3
"""Hermetic tests for init_team.py and the 8 canonical role templates."""
from __future__ import annotations

import importlib.util
import json
import pathlib
import re
import subprocess
import tempfile
import tomllib
import unittest

HERE = pathlib.Path(__file__).resolve().parent


def _resolve_paths() -> tuple[pathlib.Path, pathlib.Path, pathlib.Path]:
    direct_script = HERE / "init_team.py"
    direct_agents = HERE / "team-agents"
    direct_skills = HERE / "dev-skills"
    if direct_script.is_file() and direct_agents.is_dir():
        return direct_script, direct_agents, direct_skills
    root = HERE.parent
    return root / "scripts" / "init_team.py", root / "agents", root / "skills"


SCRIPT_PATH, AGENTS_DIR, SKILLS_DIR = _resolve_paths()


def _load_mod():
    spec = importlib.util.spec_from_file_location("init_team", SCRIPT_PATH)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


MOD = _load_mod()


class InitTeamTests(unittest.TestCase):
    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["python", "-X", "utf8", "-B", str(SCRIPT_PATH), *args],
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )

    def test_canonical_templates_valid_and_zero_hardcoding(self) -> None:
        self.assertTrue(AGENTS_DIR.is_dir(), f"Missing agents dir: {AGENTS_DIR}")
        forbidden_re = re.compile(
            r"(administrator|bot-[4-9]|devops-sre|项目构建skill|[cf]:\\|appdata/local/temp|\borca\b)",
            re.I,
        )
        self.assertEqual(len(MOD.ALL_ROLES), 8)
        for role in MOD.ALL_ROLES:
            af = AGENTS_DIR / f"{role}.md"
            errs = MOD._validate_md_agent(af, role)
            self.assertEqual(errs, [], f"{role}: {errs}")
            text = af.read_text(encoding="utf-8")
            self.assertIsNone(forbidden_re.search(text), f"Hardcoded/internal term in {role}.md")
            rendered = MOD._render_codex_toml(role, text)
            parsed = tomllib.loads(rendered.decode("utf-8"))
            self.assertEqual(parsed["name"], role)
            self.assertNotIn("model", parsed)
            if role == "reviewer":
                self.assertEqual(parsed.get("sandbox_mode"), "read-only")
            else:
                self.assertNotIn("sandbox_mode", parsed)

        readme = AGENTS_DIR / "README.md"
        self.assertTrue(readme.is_file())
        raw = readme.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw)
        self.assertIsNone(forbidden_re.search(raw.decode("utf-8")))

    def test_user_scope_apply_check_drift_and_uninstall_preserves_custom(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp) / "home"
            (home / ".claude" / "agents").mkdir(parents=True)
            (home / ".codex" / "agents").mkdir(parents=True)
            custom_md = home / ".claude" / "agents" / "my-custom.md"
            custom_toml = home / ".codex" / "agents" / "my-custom.toml"
            custom_md.write_bytes(b"---\nname: my-custom\ndescription: keep\n---\n# Keep\n")
            custom_toml.write_bytes(b'name = "my-custom"\ndescription = "keep"\ndeveloper_instructions = "keep"\n')

            common = ["--agents-source", str(AGENTS_DIR), "--skills-source", str(SKILLS_DIR), "--home", str(home), "--json"]
            r_apply = self._run("--apply", *common)
            self.assertEqual(r_apply.returncode, 0, r_apply.stdout + r_apply.stderr)
            data = json.loads(r_apply.stdout)
            self.assertTrue(data["ok"])
            self.assertTrue(data["skills_ok"])
            self.assertEqual(len(data["roles"]), 6)

            # Idempotent re-run & check pass
            r_apply2 = self._run("--apply", *common)
            self.assertEqual(r_apply2.returncode, 0, r_apply2.stderr)
            r_chk = self._run("--check", *common)
            self.assertEqual(r_chk.returncode, 0, r_chk.stdout)
            self.assertTrue(json.loads(r_chk.stdout)["all_ok"])

            # Drift must trigger rc=1
            rev = home / ".codex" / "agents" / "reviewer.toml"
            rev.write_bytes(rev.read_bytes() + b"\n# drift\n")
            r_drift = self._run("--check", *common)
            self.assertEqual(r_drift.returncode, 1)
            self.assertFalse(json.loads(r_drift.stdout)["all_ok"])

            # Uninstall deletes managed files only
            r_rm = self._run("--uninstall", "--home", str(home), "--json")
            self.assertEqual(r_rm.returncode, 0, r_rm.stderr)
            self.assertTrue(custom_md.is_file())
            self.assertTrue(custom_toml.is_file())
            self.assertFalse((home / ".claude" / "agents" / "backend.md").exists())
            self.assertFalse((home / ".codex" / "agents" / "reviewer.toml").exists())
            self.assertFalse((home / ".claude" / "agents" / MOD.MANIFEST_NAME).exists())

    def test_project_scope_full_preset_all_three_hosts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = pathlib.Path(tmp) / "proj"
            project.mkdir()
            args = [
                "--apply", "--scope", "project", "--preset", "full",
                "--project", str(project),
                "--agents-source", str(AGENTS_DIR),
                "--skills-source", str(SKILLS_DIR),
                "--json",
            ]
            r = self._run(*args)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            rep = json.loads(r.stdout)
            self.assertTrue(rep["ok"])
            self.assertEqual(len(rep["targets"]), 3)
            for role in MOD.ALL_ROLES:
                self.assertTrue((project / ".claude" / "agents" / f"{role}.md").is_file())
                self.assertTrue((project / ".agents" / "agents" / f"{role}.md").is_file())
                tf = project / ".codex" / "agents" / f"{role}.toml"
                parsed = tomllib.loads(tf.read_text(encoding="utf-8"))
                self.assertEqual(parsed["name"], role)
            # Check passes with rc=0
            r_chk = self._run(
                "--check", "--scope", "project", "--preset", "full",
                "--project", str(project),
                "--agents-source", str(AGENTS_DIR),
                "--skills-source", str(SKILLS_DIR),
                "--json",
            )
            self.assertEqual(r_chk.returncode, 0, r_chk.stdout)

    def test_dynamic_bot_root_detection_and_sync_without_touching_soul(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            home = root / "home"
            bot_root = root / "bots"
            fe_bot = bot_root / "alpha-fe"
            (fe_bot / "skills").mkdir(parents=True)
            (fe_bot / ".agents" / "skills").mkdir(parents=True)
            (fe_bot / "bot.json").write_text(json.dumps({"name": "前端工程师", "purpose": "UI"}, ensure_ascii=False), encoding="utf-8")
            soul = fe_bot / "SOUL.md"
            original_soul = b"# Original SOUL\nkeep exact bytes\n"
            soul.write_bytes(original_soul)

            r = self._run(
                "--apply", "--preset", "core",
                "--home", str(home),
                "--bot-root", str(bot_root),
                "--sync-bots",
                "--agents-source", str(AGENTS_DIR),
                "--skills-source", str(SKILLS_DIR),
                "--json",
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            rep = json.loads(r.stdout)
            mb = rep["orchestrator_bots"]
            self.assertTrue(mb["detected"])
            self.assertIn("frontend", mb["matched_roles"])
            missing_names = {m["role"] for m in mb["missing_roles"]}
            self.assertEqual(missing_names, {"architect", "backend", "reviewer", "qa", "devops"})
            self.assertEqual(soul.read_bytes(), original_soul)
            self.assertTrue((fe_bot / "skills" / "frontend-ui-craft" / "SKILL.md").is_file())
            self.assertTrue((fe_bot / ".agents" / "skills" / "frontend-ui-craft" / "SKILL.md").is_file())
            self.assertFalse((fe_bot / "skills" / "production-shipping").exists())

    def test_doctor_detects_dead_soul_memory_bloat_boilerplate_and_strays(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            home = root / "home"
            bot_root = root / "bots"
            shared_para = (
                "这是一段被整批复制粘贴进多个专职岗位灵魂文件的超长样板规则，"
                "它把前端适配、后端事务、移动端抽屉、抓包排查、数据库加密与评审约束"
                "全部塞进一个超过一百六十个字符的段落里，导致每个岗位丧失专业聚焦并稀释关键红线。"
                "重复出现三次以上时健康诊断应当稳定捕获并给出提醒，确保角色提示保持精炼清晰。"
                "此外，样板段落越长越容易让模型在真正关键的领域判断与边界核验上分散注意力，必须拆回对应岗位专属模板并保持简短可执行。"
            )
            # First bootstrap host agents/skills cleanly so host check passes
            r_init = self._run(
                "--apply", "--preset", "core", "--home", str(home),
                "--agents-source", str(AGENTS_DIR), "--skills-source", str(SKILLS_DIR), "--json",
            )
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)

            specs = [
                ("b-fe", "前端工程师"),
                ("b-be", "后端工程师"),
                ("b-qa", "QA / 测试"),
            ]
            for dname, bname in specs:
                bd = bot_root / dname
                (bd / "skills").mkdir(parents=True)
                (bd / "bot.json").write_text(json.dumps({"name": bname}, ensure_ascii=False), encoding="utf-8")
                extra = "Read assets/templates/ROLES.md first.\n" if dname == "b-fe" else ""
                (bd / "SOUL.md").write_text(f"# {bname}\n\n{extra}{shared_para}\n", encoding="utf-8")
                if dname == "b-qa":
                    (bd / "MEMORY.md").write_text("SHA256SUMS note\n" + ("x" * 15000) + "\n", encoding="utf-8")
                    for i in range(8):
                        (bd / f"stray-{i}.txt").write_text("tmp\n", encoding="utf-8")

            r_doc = self._run(
                "--doctor", "--preset", "core", "--home", str(home),
                "--bot-root", str(bot_root),
                "--agents-source", str(AGENTS_DIR), "--skills-source", str(SKILLS_DIR), "--json",
            )
            self.assertEqual(r_doc.returncode, 1, r_doc.stdout + r_doc.stderr)
            rep = json.loads(r_doc.stdout)
            counts = rep["finding_counts"]
            self.assertGreaterEqual(counts.get("dead_soul_path", 0), 1)
            self.assertGreaterEqual(counts.get("soul_boilerplate_clone", 0), 1)
            self.assertGreaterEqual(counts.get("memory_bloat", 0), 1)
            self.assertGreaterEqual(counts.get("stale_memory_directive", 0), 1)
            self.assertGreaterEqual(counts.get("bot_root_strays", 0), 1)
            self.assertGreaterEqual(counts.get("missing_role_skills", 0), 1)

    def test_sync_souls_backs_up_and_specializes_without_touching_controller(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            home = root / "home"
            cfg_dir = home / ".agents" / "team-guard"
            cfg_dir.mkdir(parents=True)
            (cfg_dir / "config.json").write_text(json.dumps({"controller_bots": ["ctrl"]}), encoding="utf-8")

            bot_root = root / "bots"
            ctrl = bot_root / "ctrl"
            ctrl.mkdir(parents=True)
            (ctrl / "bot.json").write_text(json.dumps({"name": "总控"}, ensure_ascii=False), encoding="utf-8")
            ctrl_bytes = b"# Controller SOUL\nnever touch\n"
            (ctrl / "SOUL.md").write_bytes(ctrl_bytes)

            for dname, bname in (("b-fe", "前端工程师"), ("b-rev", "代码评审 / 资深工程师"), ("b-qa", "QA / 测试")):
                bd = bot_root / dname
                (bd / "skills").mkdir(parents=True)
                (bd / "bot.json").write_text(json.dumps({"name": bname}, ensure_ascii=False), encoding="utf-8")
                (bd / "SOUL.md").write_text(f"# Old {bname}\nassets/templates/ROLES.md\n", encoding="utf-8")

            r_apply = self._run(
                "--apply", "--preset", "core", "--home", str(home),
                "--bot-root", str(bot_root), "--sync-bots", "--sync-souls",
                "--agents-source", str(AGENTS_DIR), "--skills-source", str(SKILLS_DIR), "--json",
            )
            self.assertEqual(r_apply.returncode, 0, r_apply.stdout + r_apply.stderr)
            rep = json.loads(r_apply.stdout)
            self.assertEqual(ctrl.joinpath("SOUL.md").read_bytes(), ctrl_bytes)
            self.assertEqual(len(rep["bot_souls_synced"]), 3)
            for item in rep["bot_souls_synced"]:
                self.assertTrue(item["changed"])
                self.assertTrue(pathlib.Path(item["backup"]).is_file())
                soul_txt = (pathlib.Path(item["bot_dir"]) / "SOUL.md").read_text(encoding="utf-8")
                self.assertNotIn("assets/templates/ROLES.md", soul_txt)
                self.assertIn("## 多 Bot 运行时边界", soul_txt)

            # Doctor should now show 0 soul issues (and 0 errors)
            r_doc = self._run(
                "--doctor", "--preset", "core", "--home", str(home),
                "--bot-root", str(bot_root),
                "--agents-source", str(AGENTS_DIR), "--skills-source", str(SKILLS_DIR), "--json",
            )
            self.assertEqual(r_doc.returncode, 0, r_doc.stdout + r_doc.stderr)
            d_rep = json.loads(r_doc.stdout)
            self.assertEqual(d_rep["errors_count"], 0)
            self.assertEqual(d_rep["finding_counts"].get("dead_soul_path", 0), 0)
            self.assertEqual(d_rep["finding_counts"].get("soul_boilerplate_clone", 0), 0)
            self.assertEqual(d_rep["finding_counts"].get("missing_role_skills", 0), 0)


if __name__ == "__main__":
    unittest.main()
