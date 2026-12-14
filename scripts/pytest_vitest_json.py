"""pytest_vitest_json.py — pytest 插件：输出 vitest 形状的 JSON 报告。

## 为什么

`@stackbilt/agent-acceptance`（成熟验收工具）的 `parseVitestJsonReport` 只认：

    {"numPassedTests": <int>, "numFailedTests": <int>, "success": <bool>}

我们的测试栈是 pytest。**这是适配层，不是重写** —— 工具负责「自己重跑 + 不信 agent」，
我们只负责把 pytest 的结果翻译成它认识的形状。

用法（验收工具调用时）：

    set ACCEPTANCE_JSON_OUT=<path>
    python -X utf8 -B -m pytest tests -q -p pytest_vitest_json

环境变量 `ACCEPTANCE_JSON_OUT` 指定输出路径；未设置则默认 `.acceptance/pytest-report.json`。
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys


class VitestJsonPlugin:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.total = 0

    def pytest_runtest_logreport(self, report):
        if report.when != "call":
            # setup/teardown 失败也算失败
            if report.failed:
                self.failed += 1
                self.total += 1
            return
        self.total += 1
        if report.passed:
            self.passed += 1
        elif report.failed:
            self.failed += 1

    def pytest_sessionfinish(self, session, exitstatus):
        out = os.environ.get("ACCEPTANCE_JSON_OUT") or ".acceptance/pytest-report.json"
        path = pathlib.Path(out)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "numPassedTests": self.passed,
            "numFailedTests": self.failed,
            "numTotalTests": self.total,
            "success": self.failed == 0 and int(exitstatus) == 0,
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                        encoding="utf-8")


def pytest_configure(config):
    config.pluginmanager.register(VitestJsonPlugin(), "vitest_json_plugin")

def main(argv=None):
    parser = argparse.ArgumentParser(description="Run pytest with a Vitest-shaped JSON report.")
    parser.add_argument("pytest_args", nargs=argparse.REMAINDER,
                        help="arguments passed to pytest")
    args = parser.parse_args(argv)
    command = [sys.executable, "-m", "pytest", *args.pytest_args,
               "-p", "pytest_vitest_json"]
    return subprocess.call(command)


if __name__ == "__main__":
    raise SystemExit(main())
