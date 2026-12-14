"""status --project 的公开回归：只读定位、不执行、不写入。"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("status", ROOT / "scripts" / "status.py")
st = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(st)


class StatusCountsTests(unittest.TestCase):
    def test_counts_match_the_tree(self):
        """**反例**：脚本数/测试文件数与目录不一致，必须红。"""
        d = st.collect()
        self.assertEqual(d["scripts"], len(list((ROOT / "scripts").glob("*.py"))),
                         "脚本数算错")
        self.assertEqual(d["test_files"], len(list((ROOT / "tests").glob("test_*.py"))),
                         "测试文件数算错")
        self.assertNotEqual(d["scripts"], 0, "脚本数为 0 说明统计没跑")


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="project-status-")
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve()

    def write(self, name, text=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def inspect(self, path=".", expected=0):
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(ROOT / "scripts/status.py"), "--project", path],
            cwd=self.root, capture_output=True, text=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(result.returncode, expected, result.stderr or result.stdout)
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)

    def test_empty_unknown_and_invalid_paths(self):
        data = self.inspect()
        self.assertEqual(data["project_root"], str(self.root))
        self.assertTrue(data["empty"])
        self.assertEqual(list(self.root.iterdir()), [])
        self.write("existing.go")
        data = self.inspect()
        self.assertFalse(data["empty"])
        self.assertEqual(data["commands"], [])
        self.assertTrue(data["warnings"])
        for path in ("existing.go", "missing dir"):
            self.assertTrue(self.inspect(path, 2)["error"])
        self.assertFalse((self.root / "missing dir").exists())

    def test_standalone_python_and_adjacent_test_are_never_run(self):
        marker = self.root / "executed"
        side_effect = f"open({str(marker)!r}, 'w').close()\n"
        self.write("todo.py", side_effect + 'if __name__ == "__main__":\n    try: main()\n    except Exception: raise')
        self.write("test_todo.py", side_effect + (
            "from tempfile import TemporaryDirectory\n"
            "with TemporaryDirectory() as folder:\n"
            "    def run(*args): return ['1 [ ] milk']\n"
            "    assert run('list', '--pending') == ['1 [ ] milk']\n"
        ))
        self.write("todo.sqlite3", "private data")
        before = sorted(self.root.iterdir())
        data = self.inspect()
        self.assertFalse(data["executed"])
        self.assertEqual(sorted(self.root.iterdir()), before)
        self.assertNotIn("private", json.dumps(data))
        self.assertEqual(data["commands"], [
            {"kind": "start", "cwd": ".", "argv": ["python", "todo.py"], "source": "todo.py#__main__"},
            {"kind": "test", "cwd": ".", "argv": ["python", "test_todo.py"], "source": "test_todo.py#top-level-assert"},
        ])
        self.assertCountEqual(data["entrypoints"], [
            {"kind": "start", "path": "todo.py", "source": "__main__"},
            {"kind": "test", "path": "test_todo.py", "source": "top-level-assert"},
        ])


if __name__ == "__main__":
    unittest.main()
