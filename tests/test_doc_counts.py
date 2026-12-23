"""文档里的数字断言必须和代码一致。

SKILL.md 说「六问」「十个脚本」「六处」。这三句都是可验证的：
问的个数在 self_check.CHECKS，脚本的个数在 scripts/*.py，部署处数在
run.cmd / run 的目标列表。任何一边改了另一边没跟上，这条会红。
"""
from __future__ import annotations

import importlib.util
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SKILL = ROOT / "SKILL.md"

CN = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6,
      "七": 7, "八": 8, "九": 9, "十": 10,
      "十一": 11, "十二": 12, "十三": 13, "十四": 14,
      "十五": 15, "十六": 16, "十七": 17, "十八": 18,
      "十九": 19, "二十": 20, "二十一": 21, "二十二": 22}


def _text() -> str:
    return SKILL.read_text(encoding="utf-8", errors="replace")


def _self_check():
    spec = importlib.util.spec_from_file_location(
        "self_check", ROOT / "scripts" / "self_check.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class DocCounts(unittest.TestCase):
    def test_question_count_matches_self_check(self):
        """**反例**：加了第七问、文档还写「六问」，必须红。"""
        sc = _self_check()
        n = len(sc.CHECKS)
        text = _text()
        cn = next((k for k, v in CN.items() if v == n), None)
        if cn is None:
            self.fail(f"{n} 问没有对应中文数字 —— 修：扩展 CN 映射")
        self.assertIn(f"{cn}问", text, f"文档没写「{cn}问」，而 self_check 有 {n} 项")

    def test_script_count_matches(self):
        """**反例**：加/删脚本没改文档数字，必须红。"""
        n = len(list((ROOT / "scripts").glob("*.py")))
        text = _text()
        cn = next((k for k, v in CN.items() if v == n), None)
        if cn is None:
            self.fail(f"{n} 个脚本没有对应中文数字 —— 修：扩展 CN 映射")
        ok = (f"{cn}个脚本" in text) or (f"{cn}个" in text and "脚本" in text)
        self.assertTrue(ok, f"文档没写「{cn}个脚本」，而 scripts/ 有 {n} 个")

    def test_deploy_locations_match_run_scripts(self):
        """**反例**：部署目标增删没改文档，必须红。"""
        bat = (ROOT / "run.cmd").read_text(encoding="utf-8", errors="replace")
        m = re.search(r"for %%D in \((.*?)\)", bat, re.S)
        self.assertIsNotNone(m, "run.cmd 里找不到部署目标列表")
        n = len(re.findall(r"%USERPROFILE%|%BOT%|\.agents|\.claude|\.codex", m.group(1)))
        # 目标列表是路径片段，按行数更稳
        n = len([ln for ln in m.group(1).splitlines() if ln.strip().strip(",").strip()])
        cn = next((k for k, v in CN.items() if v == n), None)
        if cn is None:
            self.fail(f"{n} 处没有对应中文数字 —— 修：扩展 CN 映射")
        text = _text()
        ok = (f"{cn}处" in text) or (f"{cn}个位置" in text)
        self.assertTrue(ok, f"文档没写「{cn}处」部署，而 run.cmd 有 {n} 个目标")

    def test_research_gate_comes_first(self):
        """反例：只在后文提到调研，或只列工具却遗漏未调研、临时夹具的边界。"""
        skill = _text().partition("\n---\n")[2].lstrip().partition("\n#")[0]
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        intro = readme.partition("\n")[2].lstrip().partition("\n#")[0]
        for section in (skill, intro):
            self.assertRegex(section, r"^#{1,2} 最高优先级")
            for term in ("先调研", "成熟项目", "research_pending", "Skill eval"):
                self.assertIn(term, section)
        for term in ("调研证据", "最小实现边界", "验证方式", "迁移路径"):
            self.assertIn(term, skill)
        for path in ("stride-so/matrix", "A-normal/skills/blob/main/engineering-growth/SKILL.md",
                     "garrytan/gstack/blob/main/retro/SKILL.md"):
            self.assertIn(f"](https://github.com/{path})", intro)

    def test_readme_onboarding_includes_record(self):
        """**反例**：README 只写 verify 不写 --record，新克隆会卡在 Q5。

        Q6 靠证据、Q5 靠状态文件，是两个不同的运行态。只说一个，
        读者会以为跑完就是绿的 —— 第 44 轮我在干净克隆上就这么卡过。
        """
        text = (ROOT / "README.md").read_text(encoding="utf-8", errors="replace")
        self.assertIn("run verify", text, "README 没写 verify")
        self.assertIn("--record", text, "README 没写 self_check --record，新克隆会卡在 Q5")
        self.assertIn("run deploy", text, "README 没写 deploy")


if __name__ == "__main__":
    unittest.main()
