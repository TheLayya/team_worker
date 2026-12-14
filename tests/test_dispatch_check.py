"""dispatch_check 判据实测（派单必须点名 skill）。"""
from __future__ import annotations

import importlib.util
import pathlib as pathlib
import subprocess
import sys
import tempfile
import unittest

SKILL = pathlib.Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "dispatch_check", SKILL / "scripts" / "dispatch_check.py")
dc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dc)

GOOD = ("后端工程师：加载 api-designer，跑 scripts/contract_lint.py，"
        "实际工作区：F:/worktrees/T-132，Orca run_id=run-42，"
        "验收=exit 0 且有 ev-id")
BAD = "T-132 app.py 第 5 批：relay/deployment 组装"


class DispatchCheckTests(unittest.TestCase):
    def test_bad_brief_is_rejected(self):
        """**反例**：不点名 skill 的 brief 必须拒。"""
        r = dc.check(BAD)
        self.assertFalse(r["ok"], "没点名 skill 却判合格 = 空转")
        self.assertTrue(any("skill:" in m for m in r["missing"]))

    def test_good_brief_passes(self):
        r = dc.check(GOOD)
        self.assertTrue(r["ok"], f"合格 brief 被拒: {r['missing']}")
        self.assertEqual(r["skill"], ["api-designer"])
        self.assertEqual(r["validator"], ["contract_lint"])

    def test_real_dispatch_briefs_are_rejected(self):
        """**反例**：只有任务主题、没有 skill/校验器/验收口径的派单，必须被判不合格。

        2026-12-06 实测：它 25 个会话里点名 skill 的比例是 0/25。
        这两条是真实主题，一条命名了任务、一条命名了文件，都没点名 skill。
        """
        real = [
            "派单人: T-092 最短闭环·切片1：修复示例接口换承载 409"
            "（小提交+单夹具），19:10 实物",
            "大文件拆分切片2：business_preparation_service.py（16:10 首件）",
        ]
        for brief in real:
            r = dc.check(brief)
            self.assertFalse(r["ok"], f"真实派单被判合格了: {brief[:40]}")
            self.assertTrue(any("skill:" in m for m in r["missing"]),
                            f"没报出缺 skill: {brief[:40]}")

    def test_template_example_actually_passes(self):
        """**反例**：模板里自称能过的样例如果过不了，模板就是骗人的。

        从 templates/dispatch-brief.md 里抽出那段「过了的单」，跑一遍。
        """
        import re as _re
        tpl = SKILL / "templates" / "dispatch-brief.md"
        text = tpl.read_text(encoding="utf-8", errors="replace")
        m = _re.search(r"```\n(岗位：后端工程师.*?)\n```", text, _re.S)
        self.assertIsNotNone(m, "模板里找不到「过了的单」样例")
        r = dc.check(m.group(1))
        self.assertTrue(r["ok"], f"模板样例过不了: {r['missing']}")

    def test_workspace_and_pointer_keywords(self):
        base = "后端工程师 加载 api-designer 跑 contract_lint 验收 exit 0"
        for workspace in ("worktree=wt-1", "工作区=wt-1", "实际工作区=wt-1"):
            r = dc.check(f"{base} {workspace} task_id=task-1")
            self.assertTrue(r["ok"], f"工作区关键词应通过: {workspace}: {r['missing']}")
        for pointer in ("run_id=run-1", "task_id=task-1", "dispatch_id=d-1", "msg_id=m-1", "Orca 指针=ptr-1"):
            r = dc.check(f"{base} 实际工作区=wt-1 {pointer}")
            self.assertTrue(r["ok"], f"指针关键词应通过: {pointer}: {r['missing']}")

    def test_placeholders_do_not_pass(self):
        base = "后端工程师 加载 api-designer 跑 contract_lint 验收 exit 0"
        for text in (
            f"{base} 实际工作区：<Orca worktree 路径> Orca 指针：<run_id>",
            f"{base} 实际工作区=[WORKTREE] run_id=[RUN_ID]",
        ):
            r = dc.check(text)
            self.assertFalse(r["ok"], f"占位符 brief 被放行: {r}")

    def test_self_review_declaration_is_rejected(self):
        brief = GOOD + "\n实现者：Backend  \n复核者：QA\n- Reviewer =  backend\t"
        r = dc.check(brief)
        self.assertFalse(r["ok"], "任何一位复核者与实现者声明相同都必须拒")
        self.assertTrue(any(m.startswith("independent-review:") for m in r["missing"]))

    def test_distinct_review_declarations_pass(self):
        brief = GOOD + "\nImplementer: backend\nReviewer: QA\n复核者：Reviewer"
        r = dc.check(brief)
        self.assertTrue(r["ok"], f"不同的复核声明被拒: {r['missing']}")

    def test_empty_declarations_do_not_identify_a_person(self):
        brief = GOOD + "\n实现者： \n复核者： \n  验收人未填"
        self.assertTrue(dc.check(brief)["ok"])

    def test_write_scope_exact_conflict_is_reported(self):
        brief = GOOD + "\n后端写入：server.py, app.js\n前端写入：app.js, styles.css\n共享文件由集成者维护"
        r = dc.check(brief)
        self.assertFalse(r["ok"])
        self.assertEqual(r["write_scope_conflicts"], ["app.js"])
        self.assertEqual(len(r["missing"]), 1)
        self.assertTrue(r["missing"][0].startswith("write-scope:"))
        self.assertNotIn("server.py", str(r))

    def test_scope_normalization_and_component_boundaries(self):
        for first, second, expected in (
            ("./src/", "src/pages/app.js", ["src", "src/pages/app.js"]),
            (r".\Web\APP.js", "web/app.js", ["web/app.js"]),
            (r".\src\app.js", "src", ["src", "src/app.js"]),
            ("src/", "src2/app.js", []),
        ):
            with self.subTest(first=first, second=second):
                r = dc.check(f"{GOOD}\n- 后端 写入文件: {first}\n前端改动范围：{second}")
                self.assertEqual(r["write_scope_conflicts"], expected)
                self.assertEqual(r["ok"], not expected)

    def test_old_briefs_and_same_owner_stay_compatible(self):
        for extra in ("", "后端负责服务端，前端负责页面", "后端写集：\n前端写集：",
                      "后端写入：修复登录功能\n前端改动范围：修复登录功能",
                      "后端写入：[FILE_A]\n前端写集：[FILE_A]", "后端写入：...\n前端写集：...",
                      "<后端>写集：app.js\n前端写集：app.js",
                      "backend写入：app.js、styles.css\nbackend写集：app.js\nQA写集：tests/",
                      "后端写集：src/, src/app.js, ./src/app.js"):
            with self.subTest(extra=extra):
                r = dc.check(f"{GOOD}\n{extra}")
                self.assertTrue(r["ok"], r["missing"])
                self.assertEqual(r["write_scope_conflicts"], [])

    def test_invalid_paths_not_echoed_or_counted(self):
        r = dc.check(GOOD + "\n后端写入：C:\\repo\\server.py, ../private.py, src/*.py\n前端写入：app.js")
        self.assertTrue(r["ok"])
        self.assertEqual(r["write_scope_owners"], 1)
        self.assertTrue(r["write_scope_errors"])
        self.assertNotIn("private.py", str(r))

    def run_scopes(self, text, source="-"):
        return subprocess.run([sys.executable, "-X", "utf8", "-B", dc.__file__, "--scopes", source],
                              input=text, capture_output=True, encoding="utf-8", check=False)

    def test_scopes_cli_stdin_and_file(self):
        brief = "后端写入：server.py, test_server.py\n前端写入：app.js, styles.css"
        result = self.run_scopes(brief)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("owners=2", result.stdout)
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "分工.md"
            path.write_text(brief.replace("test_server.py", "app.js"), encoding="utf-8")
            result = self.run_scopes("", path)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("app.js", result.stdout)
            self.assertNotIn("server.py", result.stdout)

    def test_scopes_cli_utf8_bom(self):
        brief = "后端写入：a.py\n前端写入：b.py\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "brief.md"
            path.write_text(brief, encoding="utf-8-sig")
            for result in (self.run_scopes("", path), self.run_scopes("\ufeff" + brief)):
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("owners=2", result.stdout)

    def test_scopes_cli_real_card_and_conflict(self):
        template = (SKILL / "templates" / "dispatch-brief.md").read_text(encoding="utf-8")
        card = template.split("```text\n", 1)[1].split("\n```", 1)[0]
        result = self.run_scopes(card)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("owners=3", result.stdout)
        result = self.run_scopes(card.replace("order-app/test_server.py", "order-app/app.js", 1))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("write-scope:", result.stdout)
        self.assertIn("order-app/app.js", result.stdout)

    def test_scopes_cli_requires_complete_named_declarations(self):
        valid = "后端写入：server.py\n前端写入：app.js\n"
        for text in ("", GOOD, "backend写入：a.py\nbackend写集：b.py", valid + "写集：a.py",
                     valid + "<甲>写集：a.py", valid + "甲写集：", valid + "甲写集：<文件>",
                     valid + "甲写集：src/*.py, b.py", valid + "甲写集：../a.py",
                     valid + "甲写集：/a.py", valid + r"甲写集：C:\repo\a.py"):
            with self.subTest(text=text):
                result = self.run_scopes(text)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("write-scope:", result.stdout)

    def test_each_missing_item_is_reported(self):
        """六项缺一不可，逐项检验。"""
        cases = {
            "skill": "后端工程师 跑 contract_lint 验收 exit 0",
            "validator": "后端工程师 加载 api-designer 验收 exit 0",
            "owner": "加载 api-designer 跑 contract_lint 验收 exit 0",
            "acceptance": "后端工程师 加载 api-designer 跑 contract_lint",
            "workspace": "后端工程师 加载 api-designer 跑 contract_lint 验收 exit 0 Orca run_id=run-1",
            "pointer": "后端工程师 加载 api-designer 跑 contract_lint 验收 exit 0 实际工作区=wt-1",
        }
        for want, text in cases.items():
            r = dc.check(text)
            self.assertFalse(r["ok"], f"缺 {want} 却判合格")
            self.assertTrue(any(m.startswith(want.split(":")[0]) for m in r["missing"]),
                            f"没有报出缺 {want}: {r['missing']}")


if __name__ == "__main__":
    unittest.main()