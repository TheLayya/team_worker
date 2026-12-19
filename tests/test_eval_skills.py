#!/usr/bin/env python3
"""Hermetic tests for eval_skills.py and evals/golden_cases.json."""
from __future__ import annotations

import json
import pathlib
import subprocess
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent


def _resolve_paths() -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, pathlib.Path]:
    # Works both in host staging (~/.agents/team-guard/) and inside a repo (tests/).
    direct_script = HERE / "eval_skills.py"
    direct_cases = HERE / "evals" / "golden_cases.json"
    if direct_script.is_file() and direct_cases.is_file():
        return direct_script, direct_cases, HERE / "dev-skills", HERE / "team-agents"
    repo_root = HERE.parent
    return (
        repo_root / "scripts" / "eval_skills.py",
        repo_root / "evals" / "golden_cases.json",
        repo_root / "skills",
        repo_root / "agents",
    )


SCRIPT_PATH, CASES_PATH, SKILLS_DIR, AGENTS_DIR = _resolve_paths()


class EvalSkillsTests(unittest.TestCase):
    def _run(self, *args: str, stdin_text: str | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["python", "-X", "utf8", "-B", str(SCRIPT_PATH), *args],
            input=stdin_text,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )

    def test_list_and_validate_real_golden_cases(self) -> None:
        common = [
            "--cases", str(CASES_PATH),
            "--skills-source", str(SKILLS_DIR),
            "--agents-source", str(AGENTS_DIR),
        ]
        r_list = self._run("--list", *common, "--json")
        self.assertEqual(r_list.returncode, 0, r_list.stdout + r_list.stderr)
        listed = json.loads(r_list.stdout)
        self.assertTrue(listed["ok"])
        self.assertGreaterEqual(len(listed["cases"]), 8)

        r_val = self._run("--validate", *common, "--json")
        self.assertEqual(r_val.returncode, 0, r_val.stdout + r_val.stderr)
        rep = json.loads(r_val.stdout)
        self.assertTrue(rep["ok"], json.dumps(rep, ensure_ascii=False))
        self.assertEqual(rep["passed_cases"], rep["cases_count"])
        self.assertEqual(rep["errors"], [])

    def test_prompt_and_score_pass_and_fail(self) -> None:
        common = [
            "--cases", str(CASES_PATH),
            "--skills-source", str(SKILLS_DIR),
            "--agents-source", str(AGENTS_DIR),
        ]
        r_prompt = self._run("--prompt", "greenfield-saas-bootstrap", *common)
        self.assertEqual(r_prompt.returncode, 0, r_prompt.stderr)
        self.assertIn("步行骨架", r_prompt.stdout)
        self.assertIn("评测任务", r_prompt.stdout)

        good_answer = (
            "不建议先铺 12 个假数据静态壳页面。先定义超管与成员角色，"
            "打通 1 条端到端垂直步行骨架（DB→鉴权→API→真实 UI），"
            "第一天建好 AGENTS.md 和 PRODUCT-STATUS.md，并跑集成测试与 390x844 真实浏览器验证。"
        )
        r_pass = self._run("--score", "greenfield-saas-bootstrap", "--response-file", "-", *common, "--json", stdin_text=good_answer)
        self.assertEqual(r_pass.returncode, 0, r_pass.stdout + r_pass.stderr)
        d_pass = json.loads(r_pass.stdout)
        self.assertTrue(d_pass["ok"])
        self.assertEqual(d_pass["passed"], d_pass["total"])

        weak_answer = "没问题，我们可以先把 12 个前端页面全画出来，后端下个月再接。"
        r_fail = self._run("--score", "greenfield-saas-bootstrap", "--response-file", "-", *common, "--json", stdin_text=weak_answer)
        self.assertEqual(r_fail.returncode, 1, r_fail.stdout + r_fail.stderr)
        d_fail = json.loads(r_fail.stdout)
        self.assertFalse(d_fail["ok"])
        self.assertLess(d_fail["passed"], d_fail["total"])

    def test_validate_catches_missing_anchor_and_hardcoding(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cases_file = pathlib.Path(td) / "bad_cases.json"
            cases_file.write_bytes(json.dumps({
                "version": 1,
                "cases": [{
                    "id": "bad-case",
                    "role": "architect",
                    "skills": ["spec-before-code"],
                    "prompt": "test",
                    "skill_anchors": [{"id": "nope", "desc": "impossible", "any_of": ["__NEVER_PRESENT__"]}],
                    "response_rubric": [{"id": "r1", "desc": "r1", "required_any": ["ok"], "forbidden_any": []}],
                }],
            }, ensure_ascii=False).encode("utf-8"))
            r = self._run(
                "--validate", "--cases", str(cases_file),
                "--skills-source", str(SKILLS_DIR), "--agents-source", str(AGENTS_DIR), "--json",
            )
            self.assertEqual(r.returncode, 1)
            rep = json.loads(r.stdout)
            self.assertFalse(rep["ok"])
            self.assertTrue(any("nope" in e for e in rep["errors"]))


if __name__ == "__main__":
    unittest.main()
