from __future__ import annotations
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
def _load():
    spec = importlib.util.spec_from_file_location("verify_ready", ROOT / "scripts" / "verify_ready.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module
class VerifyReadyTests(unittest.TestCase):
    def test_clean_repo_is_ready(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / "app.py").write_text("def run():\n    return 1\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "app.py"], check=True)
            result = _load().verify_repo(str(root))
            self.assertTrue(result["ok"], result)
    def test_forbidden_artifact_blocks(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / "evidence").mkdir()
            (root / "evidence" / "report.md").write_text("x\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "."], check=True)
            result = _load().verify_repo(str(root))
            self.assertFalse(result["ok"])
            self.assertEqual(result["checks"]["audit_artifacts"]["status"], "failed")
    def test_json_cli(self):
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", str(ROOT / "scripts" / "verify_ready.py"), "--json"], cwd=ROOT, capture_output=True, text=True)
        self.assertIn("checks", json.loads(proc.stdout))
if __name__ == "__main__":
    unittest.main()
