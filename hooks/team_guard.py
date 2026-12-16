#!/usr/bin/env python3
"""Unified PreToolUse guard and SessionStart/SubagentStart injector for Claude, Codex, and Antigravity."""
from __future__ import annotations

import json
import os
import pathlib
import posixpath
import re
import sys
import tempfile

BOT_ROOT_WHITELIST = {"soul.md", "memory.md", "agents.md", "claude.md", "gemini.md", "readme.md"}
WRITE_TOOLS = {
    "write", "edit", "multiedit",
    "write_file", "edit_file", "apply_patch",
    "write_to_file", "replace_file_content", "multi_replace_file_content",
}

SKIP_DIRS = {
    ".git", "node_modules", "dist", "build", "out", "vendor",
    "venv", ".venv", "__pycache__", "coverage", ".next", "target",
    "tests", "__tests__", "spec", "migrations", ".pytest_cache", ".ruff_cache",
}
SRC_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs"}
SKIP_FILE_RE = re.compile(r"^(?:test_.*|.*(?:_test|\.test|\.spec|\.gen|\.min|\.d)\.[a-z]+)$", re.I)
DEF_RE = re.compile(
    r"^(?:"
    r"async\s+def\s+|def\s+|class\s+|"
    r"func\s+(?:\([^)]+\)\s*)?|"
    r"export\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|type|interface)\s+|"
    r"pub\s+(?:async\s+)?(?:fn|struct|enum|trait)\s+"
    r")([A-Za-z_][A-Za-z0-9_]*)",
    re.M,
)

UNIVERSAL_INJECTION = (
    "[TEAM-GUARD] 工程执行红线：\n"
    "1. 直接在目标工作区改代码并跑项目原生测试（pytest / go test / npm test / playwright），"
    "严禁生成 SHA256SUMS、docs/reports/、evidence/ 过程报告或跑 dispatch_check / evidence_lint；\n"
    "2. 先查复用，按职责拆深模块与窄接口（不按行数硬拆，不造纯透传 helper，有两个真实实现或外部边界才建接缝）；\n"
    "3. 保持最小清晰 Diff，高风险改动必配回归测试，有意妥协标一行 `shortcut: <上限>, <何时升级>`；\n"
    "4. 提交前自简化（删死代码/重复逻辑/多余抽象），评审直看 git diff 一轮收敛。"
)

ORCA_ENGINEER_INJECTION = (
    "\n5. 常驻工程师 Bot 接单后直接在目标工作区干活，"
    "严禁再调 worker-start 套娃或另建子事项，也不得在 Bot 家目录根目录留临时草稿。"
)

REASON_NESTING = (
    "[TEAM-GUARD] 禁止三层套娃：常驻工程师 Bot 必须直接在目标工作区读写代码与跑测试，"
    "严禁再调 worker-start 起子代理（临时旁路请设 TEAM_GUARD=off）。"
)
REASON_RITUAL = (
    "[TEAM-GUARD] 禁止形式审计仪式（dispatch_check / evidence_lint / SHA256SUMS 封签 / docs/reports 过程报告）。"
    "请直接运行项目原生测试（pytest/go test/npm test/playwright）并汇报真实结果。"
)
REASON_BOT_ROOT_DRAFT = (
    "[TEAM-GUARD] 禁止在 Bot 家目录根目录遗留临时草稿/报告文件。"
    "发信请走 stdin（--body-file -），笔记放 memory/，临时物放系统临时目录（$TMPDIR / %TEMP%）。"
)


def _norm_posix(raw_path: str) -> str:
    if not raw_path or not raw_path.strip():
        return ""
    cleaned = raw_path.replace("\\", "/").strip()
    return posixpath.normpath(cleaned).lower()


def _resolve_norm_path(raw_path: str, cwd: str) -> str:
    if not raw_path or not raw_path.strip():
        return ""
    s = raw_path.replace("\\", "/").strip()
    is_abs = s.startswith("/") or bool(re.match(r"^[A-Za-z]:/", s))
    if cwd and not is_abs:
        base = cwd.replace("\\", "/").strip().rstrip("/")
        return _norm_posix(f"{base}/{s}")
    return _norm_posix(s)


def _load_config() -> dict:
    cfg_env = os.environ.get("TEAM_GUARD_CONFIG", "").strip()
    cfg_path = pathlib.Path(cfg_env) if cfg_env else pathlib.Path(__file__).resolve().parent / "config.json"
    try:
        if not cfg_path.is_file():
            return {}
        data = json.loads(cfg_path.read_text(encoding="utf-8", errors="ignore"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _detect_orca_bot(raw_cwd: str) -> tuple[str, pathlib.Path | None]:
    if not raw_cwd or not raw_cwd.strip():
        return "", None
    s = raw_cwd.replace("\\", "/").strip().rstrip("/")
    m = re.match(r"^((?:.*?/)?\.orca/bots/([^/]+))(?:/.*)?$", s, re.I)
    if not m:
        return "", None
    return m.group(2).lower(), pathlib.Path(m.group(1))


def _is_controller_bot(bot_name: str, bot_root: pathlib.Path | None, config: dict) -> bool:
    ctrl = config.get("controller_bots")
    if isinstance(ctrl, list):
        return bot_name in {str(x).strip().lower() for x in ctrl if isinstance(x, str) and x.strip()}
    if bot_root is not None:
        soul_path = bot_root / "SOUL.md"
        try:
            if soul_path.is_file():
                soul_txt = soul_path.read_text(encoding="utf-8", errors="ignore")
                return bool(re.search(r"\bcontroller\b", soul_txt, re.I))
        except OSError:
            pass
    return False


def _is_orca_engineer_cwd(raw_cwd: str, config: dict) -> bool:
    bot_name, bot_root = _detect_orca_bot(raw_cwd)
    if not bot_name:
        return False
    return not _is_controller_bot(bot_name, bot_root, config)


def _temp_prefixes() -> tuple[str, ...]:
    candidates = [
        tempfile.gettempdir(),
        os.environ.get("TMPDIR", ""),
        os.environ.get("TEMP", ""),
        os.environ.get("TMP", ""),
        "/tmp",
        "/var/tmp",
        "/private/tmp",
    ]
    prefixes: list[str] = []
    for raw in candidates:
        norm = _norm_posix(raw)
        if not norm:
            continue
        pref = norm.rstrip("/") + "/"
        if pref not in prefixes:
            prefixes.append(pref)
    return tuple(prefixes)


def _extract_payload(host: str, data: dict) -> tuple[str, str, str, list[str]]:
    if host == "antigravity":
        ws = data.get("workspacePaths") or []
        cwd = data.get("cwd") or (ws[0] if ws else "") or ""
        tc = data.get("toolCall") or {}
        tool = tc.get("name") or ""
        args = tc.get("args") or {}
        if not isinstance(args, dict):
            args = {}
        cmd = str(args.get("CommandLine") or args.get("command") or "")
        paths: list[str] = []
        for k in ("Path", "TargetFile", "file_path", "path"):
            v = args.get(k)
            if isinstance(v, str) and v.strip():
                paths.append(v.strip())
                break
        return cwd, tool, cmd, paths

    cwd = data.get("cwd") or ""
    tool = data.get("tool_name") or data.get("tool") or ""
    ti = data.get("tool_input")
    cmd = ""
    paths = []
    if isinstance(ti, dict):
        cmd = str(ti.get("command") or ti.get("cmd") or "")
        for k in ("file_path", "path", "target_file"):
            v = ti.get(k)
            if isinstance(v, str) and v.strip():
                paths.append(v.strip())
                break
        patch_txt = ti.get("patch") or ti.get("input") or ""
        if not paths and isinstance(patch_txt, str):
            for m in re.finditer(r"^\*\*\* (?:Update|Add|Delete) File:\s*(.+)$", patch_txt, re.M):
                paths.append(m.group(1).strip())
    elif isinstance(ti, str):
        if "apply_patch" in tool.lower():
            for m in re.finditer(r"^\*\*\* (?:Update|Add|Delete) File:\s*(.+)$", ti, re.M):
                paths.append(m.group(1).strip())
        else:
            cmd = ti
    return cwd, tool, cmd, paths


def _is_pure_search_cmd(cmd: str) -> bool:
    s = cmd.strip().lstrip("& ").strip()
    return bool(re.match(r"^(?:rg|grep|fgrep|egrep|findstr|select-string)\b", s, re.I))


def _is_skill_test_cwd(raw_cwd: str) -> bool:
    if not raw_cwd or not raw_cwd.strip():
        return False
    try:
        root = pathlib.Path(raw_cwd)
        if not root.is_dir():
            return False
        return (
            (root / "tests" / "test_dispatch_check.py").exists()
            or (root / "scripts" / "dispatch_check.py").exists()
        )
    except OSError:
        return False


def _check_command(raw_cwd: str, cmd: str, config: dict) -> str | None:
    if not cmd.strip():
        return None
    if _is_pure_search_cmd(cmd):
        return None

    # 1. Engineer Bot calling worker-start -> hard deny
    if _is_orca_engineer_cwd(raw_cwd, config):
        if re.search(r"\borca\s+orchestration\s+worker-start\b", cmd, re.I):
            if not re.search(r"--help\b", cmd, re.I):
                return REASON_NESTING

    # 2. Optional machine-local extra blocked command rules
    extra = config.get("extra_blocked_commands")
    if isinstance(extra, list):
        for item in extra:
            if isinstance(item, str) and item.strip():
                pat, reason = item, "[TEAM-GUARD] 该命令已被本机 team-guard 配置拦截。"
            elif isinstance(item, dict) and isinstance(item.get("pattern"), str) and item["pattern"].strip():
                pat = item["pattern"]
                reason = str(item.get("reason") or "[TEAM-GUARD] 该命令已被本机 team-guard 配置拦截。")
            else:
                continue
            try:
                if re.search(pat, cmd, re.I):
                    return reason
            except re.error:
                continue

    # 3. Formal audit rituals: evidence_lint / dispatch_check / run dispatch / SHA256SUMS generation
    is_test_runner = bool(
        re.search(r"(?:^|\s|-m\s+)(?:pytest|unittest|go\s+test|npm\s+test|vitest|jest|cargo\s+test)\b", cmd, re.I)
    )
    is_skill_repo_test = _is_skill_test_cwd(raw_cwd) and bool(
        re.search(r"(?:tests[\\/]|test_|run(?:\.cmd)?\s+test\b)", cmd, re.I)
    )
    if not (is_test_runner or is_skill_repo_test):
        if re.search(r"(?:^|[/\\\s'\"`])(?:evidence_lint|dispatch_check)\.py\b", cmd, re.I):
            if not re.search(r"--help\b", cmd, re.I):
                return REASON_RITUAL
        if re.search(r"(?:^|[;&|\s'\"`/\\])run(?:\.cmd)?['\"]?\s+dispatch\b", cmd, re.I):
            return REASON_RITUAL

    if re.search(
        r"(?:sha256sum|get-filehash|shasum).*(?:>|out-file|set-content).*?(?:sha256sums|diag_.*sums|manifest)",
        cmd,
        re.I | re.S,
    ):
        return REASON_RITUAL

    return None


def _check_write_path(p_norm: str, config: dict) -> str | None:
    if not p_norm:
        return None

    extra_allow = {
        str(x).strip().lower()
        for x in (config.get("allow_bot_root_files") or [])
        if isinstance(x, str) and x.strip()
    }

    # Bot home root stray .md/.txt drafts
    m_bot = re.search(r"(?:^|/)\.orca/bots/([^/]+)/([^/]+)$", p_norm)
    if m_bot:
        fname = m_bot.group(2)
        if fname.endswith((".md", ".txt")) and fname not in (BOT_ROOT_WHITELIST | extra_allow):
            return REASON_BOT_ROOT_DRAFT

    # Exemptions for audit path check: any Bot's memory/ & dynamic system temp dirs
    if re.search(r"(?:^|/)\.orca/bots/[^/]+/memory/", p_norm):
        return None
    if any(p_norm.startswith(pref) for pref in _temp_prefixes()):
        return None

    basename = p_norm.rsplit("/", 1)[-1]
    if basename.startswith("sha256sums"):
        return REASON_RITUAL
    if p_norm.startswith(("docs/reports/", "evidence/")) or "/docs/reports/" in p_norm or "/evidence/" in p_norm:
        return REASON_RITUAL
    if re.match(r"^(?:report|evidence|status|acceptance|signoff)-.*\.md$", basename):
        return REASON_RITUAL

    return None


def _build_code_map(cwd: str) -> str:
    if not cwd:
        return ""
    cwd_norm = _norm_posix(cwd)
    if "/.orca/bots/" in cwd_norm or cwd_norm.startswith(".orca/bots/"):
        return ""
    root = pathlib.Path(cwd)
    if not root.is_dir() or not (root / ".git").exists():
        return ""

    lines: list[str] = []
    files_seen = 0
    total_chars = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith("."))
        for fn in sorted(filenames):
            ext = os.path.splitext(fn)[1].lower()
            if ext not in SRC_EXTS or SKIP_FILE_RE.match(fn):
                continue
            files_seen += 1
            if files_seen > 200:
                break
            fpath = pathlib.Path(dirpath) / fn
            try:
                if fpath.stat().st_size > 150_000:
                    continue
                txt = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            syms = []
            for m in DEF_RE.finditer(txt):
                name = m.group(1)
                if not name.startswith("_") and name not in syms:
                    syms.append(name)
                if len(syms) >= 8:
                    break
            if syms:
                rel = os.path.relpath(fpath, root).replace("\\", "/")
                row = f"- {rel}: {', '.join(syms)}"
                if total_chars + len(row) + 1 > 1100:
                    return "\n".join(lines)
                lines.append(row)
                total_chars += len(row) + 1
        if files_seen > 200:
            break
    return "\n".join(lines)


def _emit_pretool(host: str, deny_reason: str | None) -> int:
    if host == "antigravity":
        if deny_reason:
            print(json.dumps({"decision": "deny", "reason": deny_reason}, ensure_ascii=False))
        else:
            print('{"decision":"allow"}')
        return 0
    if deny_reason:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": deny_reason,
                    }
                },
                ensure_ascii=False,
            )
        )
    return 0


def _emit_inject(host: str, event: str, text: str) -> int:
    if host == "antigravity":
        print(
            json.dumps(
                {"injectSteps": [{"systemMessage": {"systemMessage": text}}]},
                ensure_ascii=False,
            )
        )
    else:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": event,
                        "additionalContext": text,
                    }
                },
                ensure_ascii=False,
            )
        )
    return 0


def main(argv: list[str]) -> int:
    host = argv[1].lower() if len(argv) > 1 else "claude"
    event = argv[2] if len(argv) > 2 else "PreToolUse"

    if os.environ.get("TEAM_GUARD", "").strip().lower() in ("0", "false", "off"):
        if host == "antigravity" and event == "PreToolUse":
            print('{"decision":"allow"}')
        return 0

    raw = sys.stdin.read() if not sys.stdin.isatty() else ""
    data = json.loads(raw) if raw.strip() else {}
    if not isinstance(data, dict):
        data = {}

    config = _load_config()
    cwd, tool, cmd, paths = _extract_payload(host, data)

    if event == "PreToolUse":
        deny_reason = _check_command(cwd, cmd, config)
        if not deny_reason and tool.lower() in WRITE_TOOLS:
            for p in paths:
                deny_reason = _check_write_path(_resolve_norm_path(p, cwd), config)
                if deny_reason:
                    break
        return _emit_pretool(host, deny_reason)

    if event in ("SessionStart", "SubagentStart"):
        base_text = UNIVERSAL_INJECTION
        if _is_orca_engineer_cwd(cwd, config):
            base_text += ORCA_ENGINEER_INJECTION
        cmap = _build_code_map(cwd)
        text = base_text + (f"\n[CODEBASE-MAP]\n{cmap}" if cmap else "")
        return _emit_inject(host, event, text)

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except Exception:
        host_arg = sys.argv[1].lower() if len(sys.argv) > 1 else "claude"
        if host_arg == "antigravity":
            print("{}")
        sys.exit(0)
