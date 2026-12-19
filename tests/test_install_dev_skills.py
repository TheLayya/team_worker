#!/usr/bin/env python3
"""Hermetic tests for install_dev_skills.py and the 8 modular dev skills."""
from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import re
import subprocess
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent


def _resolve_paths() -> tuple[pathlib.Path, pathlib.Path]:
    # Works both in host staging (~/.agents/team-guard/) and inside a repo (tests/).
    direct_script = HERE / "install_dev_skills.py"
    direct_skills = HERE / "dev-skills"
    if direct_script.is_file() and direct_skills.is_dir():
        return direct_script, direct_skills
    repo_root = HERE.parent
    return repo_root / "scripts" / "install_dev_skills.py", repo_root / "skills"


SCRIPT_PATH, SKILLS_DIR = _resolve_paths()


def _load_installer():
    spec = importlib.util.spec_from_file_location("install_dev_skills", SCRIPT_PATH)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


MOD = _load_installer()


class InstallDevSkillsTests(unittest.TestCase):
    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["python", "-X", "utf8", "-B", str(SCRIPT_PATH), *args],
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )

    def test_real_skill_pack_integrity_and_zero_hardcoding(self) -> None:
        self.assertTrue(SKILLS_DIR.is_dir(), f"Missing skills dir: {SKILLS_DIR}")
        forbidden_re = re.compile(
            r"(administrator|bot-[4-9]|devops-sre|项目构建skill|[cf]:\\|appdata/local/temp|\borca\b)",
            re.I,
        )
        self.assertEqual(len(MOD.SKILL_NAMES), 11)
        for name in MOD.SKILL_NAMES:
            sf = SKILLS_DIR / name / "SKILL.md"
            errs = MOD._validate_skill_file(sf, name)
            self.assertEqual(errs, [], f"{name}: {errs}")
            text = sf.read_text(encoding="utf-8")
            self.assertIsNone(forbidden_re.search(text), f"Hardcoded/internal term in {name}")
            self.assertGreaterEqual(len(text.splitlines()), 35, f"{name} looks too shallow")

        upstream = SKILLS_DIR / "UPSTREAM.md"
        self.assertTrue(upstream.is_file(), "Missing UPSTREAM.md")
        raw = upstream.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw)

    def test_apply_check_idempotent_and_uninstall_preserves_user_skills(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp) / "home"
            user_skill = home / ".agents" / "skills" / "my-custom-skill"
            user_skill.mkdir(parents=True)
            (user_skill / "SKILL.md").write_bytes(b"---\nname: my-custom-skill\ndescription: keep me\n---\n# Keep\n")
            (home / ".claude").mkdir(parents=True)

            r_apply = self._run("--apply", "--source", str(SKILLS_DIR), "--home", str(home), "--json")
            self.assertEqual(r_apply.returncode, 0, r_apply.stdout + r_apply.stderr)
            payload = json.loads(r_apply.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(len(payload["targets"]), 2)

            # Re-run must be idempotent.
            r_apply2 = self._run("--apply", "--source", str(SKILLS_DIR), "--home", str(home), "--json")
            self.assertEqual(r_apply2.returncode, 0, r_apply2.stderr)

            r_check = self._run("--check", "--source", str(SKILLS_DIR), "--home", str(home), "--json")
            self.assertEqual(r_check.returncode, 0, r_check.stdout)
            check_data = json.loads(r_check.stdout)
            self.assertTrue(check_data["all_ok"])

            # Mutating one installed skill must make --check fail with exit 1.
            tampered = home / ".agents" / "skills" / "tdd-vertical" / "SKILL.md"
            tampered.write_bytes(tampered.read_bytes() + b"\n# drift\n")
            r_drift = self._run("--check", "--source", str(SKILLS_DIR), "--home", str(home), "--json")
            self.assertEqual(r_drift.returncode, 1)
            self.assertFalse(json.loads(r_drift.stdout)["all_ok"])

            # Uninstall must remove only managed skills and keep my-custom-skill intact.
            r_rm = self._run("--uninstall", "--home", str(home), "--json")
            self.assertEqual(r_rm.returncode, 0, r_rm.stderr)
            self.assertTrue((user_skill / "SKILL.md").is_file())
            self.assertFalse((home / ".agents" / "skills" / "tdd-vertical").exists())
            self.assertFalse((home / ".agents" / "skills" / MOD.MANIFEST_NAME).exists())

    def test_role_subset_and_bot_home_dual_sync_plus_dedup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            bot_home = root / "agent-home"
            (bot_home / "skills").mkdir(parents=True)
            (bot_home / ".agents" / "skills").mkdir(parents=True)

            r_apply = self._run(
                "--apply",
                "--role",
                "frontend",
                "--source",
                str(SKILLS_DIR),
                "--bot-home",
                str(bot_home),
                "--json",
            )
            self.assertEqual(r_apply.returncode, 0, r_apply.stdout + r_apply.stderr)
            data = json.loads(r_apply.stdout)
            self.assertEqual(len(data["targets"]), 2)
            for sub in ("skills", ".agents/skills"):
                for s in MOD.ROLE_PRESETS["frontend"]:
                    self.assertTrue((bot_home / sub / s / "SKILL.md").is_file())
                self.assertFalse((bot_home / sub / "production-shipping").exists())

            # Target pointing to same real directory twice must deduplicate to 1.
            same_dir = bot_home / "skills"
            r_dup = self._run(
                "--check",
                "--role",
                "frontend",
                "--source",
                str(SKILLS_DIR),
                "--target",
                str(same_dir),
                "--target",
                str(same_dir) + os.sep + ".",
                "--json",
            )
            self.assertEqual(r_dup.returncode, 0, r_dup.stdout)
            self.assertEqual(len(json.loads(r_dup.stdout)["targets"]), 1)

    def test_check_detects_bom_crlf_and_broken_directives(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = pathlib.Path(tmp) / "skills"
            bad = target / "bug-hunting-review"
            bad.mkdir(parents=True)
            (bad / "SKILL.md").write_bytes(
                b"\xef\xbb\xbf---\r\nname: bug-hunting-review\r\ndescription: x\r\n"
                b"disable-model-invocation: true\r\n---\r\nRun /setup-matt-pocock-skills\r\n"
            )
            errs = MOD._validate_skill_file(bad / "SKILL.md", "bug-hunting-review")
            self.assertIn("has UTF-8 BOM", errs)
            self.assertIn("contains CR (expected LF)", errs)
            self.assertIn("broken directive: disable_model_invocation", errs)
            self.assertIn("broken directive: dead_setup_command", errs)

    def test_role_presets_and_default_source_prefers_host_dev_skills(self) -> None:
        self.assertIn("spec-before-code", MOD.ROLE_PRESETS["frontend"])
        self.assertIn("compound-learning", MOD.ROLE_PRESETS["frontend"])
        self.assertIn("systematic-debugging", MOD.ROLE_PRESETS["reviewer"])
        self.assertIn("greenfield-bootstrap", MOD.ROLE_PRESETS["architect"])
        self.assertIn("async-integration-craft", MOD.ROLE_PRESETS["backend"])
        self.assertIn("async-integration-craft", MOD.ROLE_PRESETS["devops"])
        self.assertIn("compound-learning", MOD.ROLE_PRESETS["qa"])
        with tempfile.TemporaryDirectory() as tmp:
            parent = pathlib.Path(tmp) / "dot-agents"
            guard = parent / "team-guard"
            (parent / "skills" / "tdd-vertical").mkdir(parents=True)
            (parent / "skills" / "tdd-vertical" / "SKILL.md").write_text("stale\n", encoding="utf-8")
            (guard / "dev-skills" / "tdd-vertical").mkdir(parents=True)
            (guard / "dev-skills" / "tdd-vertical" / "SKILL.md").write_text("fresh\n", encoding="utf-8")
            fake_script = guard / "install_dev_skills.py"
            fake_script.write_bytes(SCRIPT_PATH.read_bytes())
            spec = importlib.util.spec_from_file_location("install_dev_skills_copy", fake_script)
            mod_copy = importlib.util.module_from_spec(spec)
            assert spec and spec.loader
            spec.loader.exec_module(mod_copy)
            self.assertEqual(mod_copy._default_source_dir().resolve(), (guard / "dev-skills").resolve())


if __name__ == "__main__":
    unittest.main()
