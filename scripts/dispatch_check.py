#!/usr/bin/env python3
"""dispatch_check.py — 派单 brief 必须点名 skill / 校验器 / 验收口径。

## 为什么

实测：一批派单里点名 skill 的比例长期偏低，才需要这一步自动检查。
工程师 bot 的岗位 skill 装在 `bot-N/skills/<skill>` 三处都对，但 brief 不点名，
于是工程师按自己理解干，skill 成了装饰。

写成文档没用 —— 这一步做成工具，派单前跑，不合格就拒。

## 检查项

1. **点名 skill**：brief 里必须出现至少一个已知岗位 skill 名
2. **点名校验器**：必须写清跑哪个 validator（或 skill 自带的那条）
3. **验收口径**：必须写「什么算通过」
4. **归属**：必须写清谁做（岗位名）
5. **实际工作区**：必须写明 worktree/工作区位置
6. **可回溯指针**：必须写 run_id/task_id/dispatch_id/msg_id 或 Orca 指针

若声明实现者与复核者，同值会拒；这只校对声明，不核验 Orca 身份。

用法：
    echo "..." | python scripts/dispatch_check.py -
    python scripts/dispatch_check.py brief.md
    python -X utf8 -B scripts/dispatch_check.py --scopes -

--scopes 只检查显式的相对路径，示例（每人一行，名称和路径忽略大小写）：
    后端写入：server.py, test_server.py
    前端写入：app.js, styles.css

退出码：0 = 合格；1 = 缺项或声明冲突（列出原因）。
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

# 在册岗位 skill（可继续加）
SKILLS = (
    "api-designer", "webapp-testing", "evidence-review",
    "usage-billing-review", "network-engineering", "devops-rollout-plan",
    "building-accessible-ui", "architecture-decision-records",
    "impeccable", "to-tickets", "production-project",
)

# 校验器文件名（skill 里的 scripts/*.py）
VALIDATORS = (
    "contract_lint", "web_test_plan", "evidence_lint", "billing_lint",
    "net_plan_lint", "rollout_lint", "a11y_lint", "adr_validator",
    "ticket_splitter", "ui_review", "root_triage", "self_check",
)

ROLES = (
    "后端", "前端", "QA", "测试", "架构", "DevOps", "SRE", "UX",
    "运营", "基础设施", "代码评审", "总助", "工程师",
)

# 验收口径的线索
AC_HINTS = ("验收", "口径", "算通过", "判定", "evidence", "ev-", "exit 0")
WORKSPACE_VALUE = re.compile(r"(?:worktree|工作区|实际工作区)\s*[:=：]\s*(?!<|\[)([^\r\n]+)", re.I)
POINTER_VALUE = re.compile(r"(?:run_id|task_id|dispatch_id|msg_id)\s*[:=：]\s*(?!<|\[)([A-Za-z0-9_.:-]+)", re.I)

SCOPE_LINE = re.compile(r"^(?:-\s+)?(.*?)(?:写入文件|写集|改动范围|写入)\s*[:：](.*)$")


def _has_concrete_workspace(text: str) -> bool:
    return bool(WORKSPACE_VALUE.search(text))


def _has_traceable_pointer(text: str) -> bool:
    return bool(POINTER_VALUE.search(text)) or bool(
        re.search(r"orca\s*(?:指针|pointer)\s*[:=：]\s*(?!<|\[)(\S+)", text, re.I)
    )


REVIEW_ACTOR = re.compile(r"^\s*(?:-\s+)?(implementer|实现者|reviewer|复核者)\s*[:=：](.*)$", re.I)


def _declares_self_review(text: str) -> bool:
    implementers, reviewers = set(), set()
    for line in text.splitlines():
        if match := REVIEW_ACTOR.match(line):
            role, actor = match.groups()
            if actor := actor.strip().casefold():
                actors = implementers if role.casefold() in ("implementer", "实现者") else reviewers
                actors.add(actor)
    return not implementers.isdisjoint(reviewers)


def _scope_result(text: str) -> tuple[int, list[str], list[str]]:
    """只比较声明，不访问写集路径，也不回显负责人或原文。"""
    writers: dict[pathlib.PurePosixPath, set[str]] = {}
    owners, errors = set(), []
    for number, line in enumerate(text.splitlines(), 1):
        match = SCOPE_LINE.match(line.strip())
        if not match:
            continue
        owner, body = match.groups()
        owner = owner.strip().casefold()
        if not re.fullmatch(r"\w[\w.-]*", owner):
            errors.append(f"第 {number} 行请填写负责人，如 后端写入：server.py")
            continue
        for item in re.split(r"[,，、;；]", body):
            token = item.strip().replace("\\", "/").casefold()
            path = pathlib.PurePosixPath(token)
            # 无分隔符的中文描述不推测为目录，中文目录可显式写成 目录/。
            if (path.is_absolute() or ".." in path.parts or "..." in path.parts
                    or not re.fullmatch(r"[\w./@+-]+", token) or not re.search(r"\w", token)
                    or (not token.isascii() and "/" not in token and "." not in token)):
                errors.append(f"第 {number} 行请用逗号分隔具体相对路径，去掉占位符、.. 和通配符")
                continue
            owners.add(owner)
            writers.setdefault(path, set()).add(owner)

    conflicts = set()
    for path, people in writers.items():
        if len(people) > 1:
            conflicts.add(str(path))
        for parent in path.parents:
            if parent in writers and len(people | writers[parent]) > 1:
                conflicts.update((str(parent), str(path)))
    return len(owners), errors, sorted(conflicts)


def check(text: str, *, scopes_only: bool = False) -> dict:
    text = text.removeprefix("\ufeff")
    owner_count, errors, conflicts = _scope_result(text)
    missing = []
    if conflicts:
        missing.append("write-scope: 冲突路径请只分给一人：" + ", ".join(conflicts))
    scope_info = {"write_scope_owners": owner_count, "write_scope_errors": errors,
                  "write_scope_conflicts": conflicts}
    if scopes_only:
        missing.extend(f"write-scope: {error}" for error in errors)
        if owner_count < 2:
            missing.append("write-scope: 请至少声明两位不同负责人，每行如 后端写入：server.py, test_server.py")
        return {"ok": not missing, "missing": missing, **scope_info}
    low = text.lower()
    found_skill = [s for s in SKILLS if s in low]
    found_validator = [v for v in VALIDATORS if v in low]
    found_role = [r for r in ROLES if r in text]
    has_ac = any(h in low for h in AC_HINTS)
    has_workspace = _has_concrete_workspace(text)
    has_pointer = _has_traceable_pointer(text)
    if not found_skill:
        missing.append("skill: 没点名加载哪个岗位 skill")
    if not found_validator:
        missing.append("validator: 没写跑哪个校验器")
    if not found_role:
        missing.append("owner: 没写清谁做（岗位名）")
    if not has_ac:
        missing.append("acceptance: 没写什么算通过")
    if not has_workspace:
        missing.append("workspace: 没写实际工作区/worktree")
    if not has_pointer:
        missing.append("pointer: 没写可回溯的 Orca 运行/任务指针")
    if _declares_self_review(text):
        missing.append("independent-review: 实现者与复核者声明相同；请安排不同的复核者")

    return {"ok": not missing, "missing": missing,
            "skill": found_skill, "validator": found_validator,
            "role": found_role, "has_acceptance": has_ac,
            "has_workspace": has_workspace, "has_pointer": has_pointer,
            **scope_info}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scopes", action="store_true", help="只检查至少两位负责人的写集声明")
    ap.add_argument("brief", help="brief 文件路径，或 - 从 stdin 读")
    a = ap.parse_args(argv)

    if a.brief == "-":
        text = sys.stdin.read()
    else:
        p = pathlib.Path(a.brief)
        if not p.is_file():
            raise SystemExit(f"BRIEF_MISSING: {p} —— 修：传存在的文件路径，或用 - 从 stdin 读")
        text = p.read_text(encoding="utf-8", errors="replace")

    if not text.strip() and not a.scopes:
        raise SystemExit("BRIEF_EMPTY")

    r = check(text, scopes_only=a.scopes)
    if r["ok"] and a.scopes:
        print(f"写集检查合格：owners={r['write_scope_owners']}")
        return 0
    if r["ok"]:
        print(f"派单合格：skill={r['skill']} validator={r['validator']} "
              f"role={r['role']} acceptance={r['has_acceptance']} "
              f"workspace={r['has_workspace']} pointer={r['has_pointer']}")
        return 0

    print("写集检查不合格，原因：" if a.scopes else "派单不合格，原因：")
    for m in r["missing"]:
        print(f"  - {m}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
