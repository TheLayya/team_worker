"""pytest_vitest_json 适配层判据实测（GOAL 验收标准 + 硬约束 B）。

核心契约：产出的 JSON 必须能被 `@stackbilt/agent-acceptance` 的
`parseVitestJsonReport` 接受 —— 形状为 {numPassedTests, numFailedTests, success}。
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

SKILL = pathlib.Path(__file__).resolve().parents[1]
PY = sys.executable


class VitestJsonAdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="vj11-"))
        self.out = self.tmp / "report.json"

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run_pytest(self, body: str):
        test = self.tmp / "test_x.py"
        test.write_text(body, encoding="utf-8")
        env = dict(os.environ)
        env["ACCEPTANCE_JSON_OUT"] = str(self.out)
        env["PYTHONPATH"] = str(SKILL / "scripts") + os.pathsep + env.get("PYTHONPATH", "")
        r = subprocess.run(
            [PY, "-X", "utf8", "-B", "-m", "pytest", str(test), "-q",
             "-p", "pytest_vitest_json", "--tb=no"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=300, env=env, cwd=str(self.tmp))
        return r.returncode

    def test_all_passing_reports_success(self):
        rc = self._run_pytest("def test_ok():\n    assert True\n")
        self.assertEqual(rc, 0)
        d = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(d["numPassedTests"], 1)
        self.assertEqual(d["numFailedTests"], 0)
        self.assertIs(d["success"], True)

    def test_failure_is_reported_not_swallowed(self):
        """**反例**：有失败必须如实报（否则判据空转）。"""
        rc = self._run_pytest("def test_ok():\n    assert True\n\n"
                              "def test_bad():\n    assert False\n")
        self.assertNotEqual(rc, 0)
        d = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(d["numPassedTests"], 1)
        self.assertEqual(d["numFailedTests"], 1, "失败数必须如实报")
        self.assertIs(d["success"], False, "有失败时 success 不许为 true")

    def test_cli_wrapper_runs_pytest_and_writes_report(self):
        test = self.tmp / "test_cli.py"
        test.write_text("def test_ok():\n    assert True\n", encoding="utf-8")
        env = dict(os.environ)
        env["ACCEPTANCE_JSON_OUT"] = str(self.out)
        env["PYTHONPATH"] = str(SKILL / "scripts") + os.pathsep + env.get("PYTHONPATH", "")
        r = subprocess.run(
            [PY, "-X", "utf8", "-B", str(SKILL / "scripts" / "pytest_vitest_json.py"),
             str(test), "-q", "--tb=no"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=300, env=env, cwd=str(self.tmp))
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(d["numPassedTests"], 1)
        self.assertEqual(d["numFailedTests"], 0)
        self.assertIs(d["success"], True)

    def test_shape_matches_acceptance_tool_expectation(self):
        self._run_pytest("def test_ok():\n    assert True\n")
        d = json.loads(self.out.read_text(encoding="utf-8"))
        for key in ("numPassedTests", "numFailedTests", "success"):
            self.assertIn(key, d, f"缺 {key} 会让 parseVitestJsonReport 返回 null")
            self.assertIsInstance(d["numPassedTests"], int)
            self.assertIsInstance(d["numFailedTests"], int)


if __name__ == "__main__":
    unittest.main()