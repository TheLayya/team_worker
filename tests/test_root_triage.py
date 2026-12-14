"""root_triage 的判据实测（GOAL 第 1 根 + 硬约束 B）。

每条测试造一个**故意违规**的目录树，证对应那一项会红。
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import pathlib as pathlib_mod
import shutil
import subprocess
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

SKILL = pathlib_mod.Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("root_triage", SKILL / "scripts" / "root_triage.py")
rt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rt)


class RootTriageTests(unittest.TestCase):
    def setUp(self):
        self.root = pathlib_mod.Path(tempfile.mkdtemp(prefix="rt4-"))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _write(self, rel: str, body: str = "x = 1\n"):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")

    # ── 判据 1：副本+临时占比 ─────────────────────
    def test_pollution_majority_is_must_fix(self):
        for i in range(6):
            self._write(f"reports/ops/run{i}/app.py", "x=1\n")
        self._write("src/real.py", "x=1\n")
        r = rt.triage(self.root)
        ids = [f["id"] for f in r["findings"]]
        self.assertIn("POLLUTION_MAJORITY", ids, "副本占多数必须报")
        self.assertEqual(r["verdict"], "needs_fix")
        self.assertEqual(r["pollution_pct"], 85.7)

    # ── 判据 2：同名多副本 ────────────────────────
    def test_duplicate_files_is_must_fix(self):
        for i in range(3):
            self._write(f"backend/mod{i}/app.py", "x=1\n")
        r = rt.triage(self.root)
        ids = [f["id"] for f in r["findings"]]
        self.assertIn("DUPLICATE_FILES", ids, "同名 ≥3 份必须报")

    def test_duplicates_single_copy_is_ok(self):
        self._write("backend/app.py", "x=1\n")
        r = rt.triage(self.root)
        self.assertEqual(r["verdict"], "ok", "单份文件不该报重复")

    # ── 判据 3：md 总结堆 ─────────────────────────
    def test_markdown_report_pile_is_must_fix(self):
        for i in range(51):
            self._write(f"reports/T-{i}.md", "# report\n")
        r = rt.triage(self.root)
        ids = [f["id"] for f in r["findings"]]
        self.assertIn("MARKDOWN_REPORT_PILE", ids, "md 报告 ≥50 份必须报")

    def test_goal_md_is_allowlisted(self):
        self._write("GOAL.md", "# goal\n")
        r = rt.triage(self.root)
        self.assertEqual(r["counts"].get("md 总结", 0), 0, "GOAL.md 不在白名单外")

    # ── 判据 4：超大源码文件 ──────────────────────
    def test_oversize_source_file_is_should_fix(self):
        self._write("backend/app.py", "\n".join("x = 1" for _ in range(1501)))
        r = rt.triage(self.root)
        ids = [f["id"] for f in r["findings"]]
        self.assertIn("OVERSIZE_FILES", ids, "≥1500 行必须报")


    def test_markdown_summary_is_compact_read_only_and_independent_of_gate(self):
        self._write(".agent-guard/root-thresholds.json", "bad JSON")
        for i in range(51):
            self._write(f"reports/secret-{i}.Md", "private body")
        before = {p: p.stat().st_mtime_ns for p in self.root.rglob("*")}
        for args in ([], ["--json"], ["--details", "--json"]):
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(rt.main([str(self.root), "--markdown", *args]), 0)
            text = out.getvalue()
            self.assertNotIn("private body", text)
            if "--details" not in args:
                self.assertNotIn("secret-", text)
            if "--json" in args:
                data = json.loads(text)
                self.assertEqual(data["total"], 51)
                self.assertEqual(data["bytes"], 51 * len(b"private body"))
                self.assertTrue(data["process_budget"]["reached"])
                self.assertEqual("files" in data, "--details" in args)
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.root.rglob("*")})

    def test_markdown_classes_and_explicit_retirement(self):
        retired = "\ufeff---\nstatus: retired\n---\nprivate body"
        kb = "# Lesson\n\n- level: E1\n- source: test\n"
        docs = {
            "reference": ["reports/README.MD", "SKILL.md", "docs/AGENTS.md", "GOAL.md", "CONTRIBUTING.md",
                          "CODE_STANDARDS.md", "docs/adr/0001.md", "decisions/db.md", "templates/note.md",
                          ".github/PULL_REQUEST_TEMPLATE.md"],
            "external": [".claude/skills/one/SKILL.md", "src/vendor/README.md", ".pytest_cache/tmp.md"],
            "retired": ["archive.md", "reports/old.md", "knowledge/drafts/old.md"],
        }
        for paths in docs.values():
            for name in paths:
                self._write(name, retired)
        self._write("knowledge/old.md", kb + "- status: retired\n\ntext")
        self._write("knowledge/example.md", kb + "\n- status: retired\n")
        self._write("knowledge/more.md", kb + "body\n- status: retired\n")
        self._write("knowledge/drafts/a.MD", kb + "- status: retired\n")
        self._write("knowledge/.md")
        self._write(".hidden/note.mD", "body\n---\nstatus: retired\n---")
        self._write("nested.md", "---\nexample:\n  status: retired\n---")
        self._write("open.md", "---\nstatus: retired\n")
        for vcs in (".git", ".HG", ".svn"):
            self._write(f"other/{vcs}/ignored.md")
        self._write("other.md.bak")
        docs["retired"].append("knowledge/old.md")
        docs["knowledge"] = ["knowledge/example.md", "knowledge/more.md"]
        docs["review"] = ["knowledge/.md", ".hidden/note.mD", "nested.md", "open.md"]
        docs["draft"] = ["knowledge/drafts/a.MD"]
        report = rt.markdown_report(self.root, details=True)
        expected = {name: kind for kind, paths in docs.items() for name in paths}
        self.assertEqual({f["path"]: f["category"] for f in report["files"]}, expected)
        self.assertEqual(report["total"], len(expected))
        for kind, paths in docs.items():
            group = report["categories"][kind]
            self.assertEqual(group["count"], len(paths))
            self.assertEqual(group["bytes"], sum((self.root / p).stat().st_size for p in paths))

    def test_markdown_age_and_size_budget_only_apply_to_process_files(self):
        old = time.time() - 31 * 86400
        for name in ("diary/a.md", "reports/README.md", "notes.md"):
            self._write(name)
            os.utime(self.root / name, (old, old))
        self.assertFalse(rt.markdown_report(self.root)["process_budget"]["reached"])
        self._write("reports/new.md", "x" * (1024 * 1024))
        report = rt.markdown_report(self.root, details=True)
        self.assertTrue(report["process_budget"]["reached"])
        self.assertEqual(report["expired"], 1)
        rows = {f["path"]: f for f in report["files"]}
        self.assertGreaterEqual(rows["diary/a.md"]["age_days"], 30)
        self.assertIn("提炼", rows["diary/a.md"]["advice"])
        self.assertNotIn("移出", rows["reports/new.md"]["advice"])
        for name in ("reports/README.md", "notes.md"):
            self.assertNotIn("age_days", rows[name])
            self.assertNotIn("移出", rows[name]["advice"])

    def test_markdown_hashes_whole_files_skips_external_and_survives_read_errors(self):
        body = b"\xff" + b"a" * (1024 * 1024)
        for name in ("a.md", "b.md", "c.md", "blocked.md", "node_modules/a.md", ".cache/test.md"):
            self._write(name)
            (self.root / name).write_bytes(body + (b"!" if name == "c.md" else b""))
        original = pathlib_mod.Path.open

        def guarded(path, *args, **kwargs):
            self.assertNotIn(path.parent.name, {"node_modules", ".cache"})
            if path.name == "blocked.md":
                raise PermissionError("private body")
            return original(path, *args, **kwargs)

        with patch.object(pathlib_mod.Path, "open", guarded):
            report = rt.markdown_report(self.root, details=True)
        self.assertNotIn("private body", str(report))
        self.assertEqual((report["total"], report["errors"]), (6, 1))
        self.assertEqual((report["duplicate_groups"], report["duplicate_extras"]), (1, 1))
        dupes = {f["path"]: f["duplicate_of"] for f in report["files"] if "duplicate_of" in f}
        self.assertEqual(dupes, {"b.md": "a.md"})

    def test_markdown_section_hints_are_bounded_locations_not_body_or_templates(self):
        text = "# 秘密报告\n## 结论：private\n```md\n## 根因\n```\n### 验证\n## TODO\n" + "## 决定\n" * 10
        self._write("notes.md", text)
        self._write("reports/log.md", text)
        self._write("templates/log.md", text)
        report = rt.markdown_report(self.root, details=True)
        self.assertNotIn("private", str(report))
        for item in report["files"]:
            if item["category"] == "reference":
                self.assertNotIn("sections", item)
            else:
                self.assertEqual(item["sections"], {"distill": [2, 8, 9], "verify": [6], "pending": [7]})

    def test_markdown_skips_linked_files_directories_and_windows_junctions(self):
        self._write("outside/ignored.md")
        self._write("inside/only.md")
        inside = self.root / "inside"
        if os.name == "nt":
            subprocess.run(["cmd", "/d", "/c", "mklink", "/J", "inside\\junction", "outside"],
                           cwd=self.root, capture_output=True, check=True, timeout=10)
        try:
            (inside / "link").symlink_to(self.root / "outside", target_is_directory=True)
            (inside / "alias.md").symlink_to(self.root / "outside/ignored.md")
        except OSError as exc:
            if getattr(exc, "winerror", None) != 1314:
                raise
        self.assertEqual(rt.markdown_report(inside)["total"], 1)


if __name__ == "__main__":
    unittest.main()