#!/usr/bin/env python3
"""status.py — 这个仓库现在是什么状态，全部现算，不靠记忆。

## 为什么

报告里的数字靠人记就会错：我连续几轮写「12 条知识」，实际是 11 条
（`stats` 输出一直是 E1=4 / E2=7，4+7=11）。数字错在嘴里，不在代码里，
但读者看到的是错数字。

这个命令把该报的数字一次算清：测试数、脚本数、知识条数、部署处数、
最近证据、工作区是否干净。**别再凭记忆写数字。**

用法：
    python -X utf8 scripts/status.py
    python -X utf8 scripts/status.py --json
    python -X utf8 scripts/status.py --project <目录>  # 只读 JSON，命令仅为建议
"""
from __future__ import annotations

import argparse
import ast
import json
import pathlib
import re
import stat
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _run(*cmd: str) -> str:
    try:
        r = subprocess.run(list(cmd), cwd=str(ROOT), capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=600)
        return r.stdout or ""
    except (OSError, subprocess.SubprocessError):
        return ""


def collect() -> dict:
    scripts = sorted(p.name for p in (ROOT / "scripts").glob("*.py"))
    tests = sorted(p.name for p in (ROOT / "tests").glob("test_*.py"))
    knowledge = sorted(p.stem for p in (ROOT / "knowledge").glob("?*.md") if p.is_file())

    # 最近一次运行，和最近一次成功的运行 —— 两个不同的东西。
    # 只报最后一个条目会误导：账本里可能有失败记录（例如故意造的反例），
    # 读的人会以为最后一次 verify 挂了。
    ev = ""
    ev_ok = ""
    runs = ROOT / ".agent-guard" / "verify_runs.jsonl"
    if runs.is_file():
        lines = [ln for ln in runs.read_text(encoding="utf-8-sig",
                                             errors="replace").splitlines() if ln.strip()]
        for ln in reversed(lines):
            try:
                d = json.loads(ln)
            except json.JSONDecodeError:
                continue
            label = f"{d.get('id')} exit {d.get('exit')} {'ok' if d.get('ok') else 'FAIL'}"
            if not ev:
                ev = label
            if d.get("ok") and not ev_ok:
                ev_ok = label
            if ev and ev_ok:
                break

    # 部署处数：run.cmd 的目标列表
    deploy_targets = 0
    bat = (ROOT / "run.cmd").read_text(encoding="utf-8", errors="replace")
    m = re.search(r"for %%D in \((.*?)\)", bat, re.S)
    if m:
        deploy_targets = len([ln for ln in m.group(1).splitlines()
                              if ln.strip().strip(",").strip()])

    tracking = _run("git", "ls-files").splitlines()
    dirty = _run("git", "status", "--short").splitlines()

    return {
        "scripts": len(scripts),
        "test_files": len(tests),
        "knowledge": len(knowledge),
        "deploy_targets": deploy_targets,
        "tracked_files": len([t for t in tracking if t.strip()]),
        "working_tree_dirty": len([d for d in dirty if d.strip()]),
        "last_evidence": ev or "none",
        "last_evidence_ok": ev_ok or "none",
        "knowledge_slugs": knowledge,
    }


NODE_LOCKS = {"package-lock.json": "npm", "npm-shrinkwrap.json": "npm", "pnpm-lock.yaml": "pnpm",
              "yarn.lock": "yarn", "bun.lock": "bun", "bun.lockb": "bun"}
PROJECT_FILES = {
    "manifests": {"package.json", "pyproject.toml", "requirements.txt", "setup.cfg", "setup.py", "Pipfile",
                  "pytest.ini", "tox.ini", "pnpm-workspace.yaml", "go.mod", "Cargo.toml"},
    "lockfiles": {*NODE_LOCKS, "uv.lock", "poetry.lock", "Pipfile.lock", "pdm.lock", "Cargo.lock"},
    "docs": {"README", "README.md", "README.rst", "AGENTS.md", "CONTRIBUTING.md", "CLAUDE.md"},
    "ci": {".gitlab-ci.yml", "Jenkinsfile", "azure-pipelines.yml", "bitbucket-pipelines.yml"},
}
PROJECT_DIRS = {"source_dirs": {"app", "src", "lib", "scripts", "server", "client", "frontend", "backend"},
                "test_dirs": {"tests", "test", "__tests__", "spec", "e2e"}}
MAX_PYTHON_FILES = 32
MAX_SOURCE_BYTES = 64 * 1024
SKIP_PYTHON_NAMES = {"setup.py", "secrets.py", "secret.py", "credentials.py", "config.py", "settings.py"}
FILE_KINDS = {"run": "runner", "run.cmd": "runner", "makefile": "build", "index.html": "html"}
PYTHON_HINTS = {"main.py", "app.py", "server.py", "cli.py", "run.py", "__main__.py"}


def _table(value):
    if not isinstance(value, dict):
        raise ValueError("expected a table")
    return value


def _entries(path):
    # lstat also catches Windows junctions on Python 3.11. Never follow a link.
    files, dirs = {}, {}
    for child in sorted(path.iterdir()):
        info = child.lstat()
        if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            continue
        if stat.S_ISREG(info.st_mode):
            files[child.name] = child
        elif stat.S_ISDIR(info.st_mode):
            dirs[child.name] = child
    return files, dirs


def _is_test_name(name):
    stem = pathlib.Path(name).stem.lower()
    return stem.startswith("test_") or stem.endswith("_test") or stem == "tests"


def _calls_entry(body):
    # Inspect the guarded body, not its else branch or nested definitions.
    for statement in body:
        if isinstance(statement, ast.Try) and _calls_entry(statement.body):
            return True
        if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call):
            return True
        if isinstance(statement, ast.Raise) and isinstance(statement.exc, ast.Call):
            return True
    return False


def _top_level_assert(body):
    # A script may wrap its checks in a temporary directory or a try/finally.
    for node in body:
        if isinstance(node, ast.Assert):
            return True
        if isinstance(node, (ast.With, ast.Try)) and _top_level_assert(node.body):
            return True
    return False


def _python_entry(path, test_script):
    with path.open("rb") as stream:
        data = stream.read(MAX_SOURCE_BYTES + 1)
    if len(data) > MAX_SOURCE_BYTES:
        raise ValueError("source too large")
    body = ast.parse(data.decode("utf-8-sig")).body
    for node in body:
        if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
            continue
        test = node.test
        if (len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)
                and isinstance(test.left, ast.Name) and test.left.id == "__name__"
                and isinstance(test.comparators[0], ast.Constant)
                and test.comparators[0].value == "__main__" and _calls_entry(node.body)):
            return "__main__"
    if test_script and _top_level_assert(body):
        return "top-level-assert"
    return None


def _discover_entries(cwd, files, report, add, warn):
    def hint(name, kind, source="filename"):
        report["entrypoints"].append({"kind": kind, "path": (cwd / name).as_posix(), "source": source})

    candidates = []
    for name in files:
        lower = name.lower()
        if lower in FILE_KINDS:
            hint(name, FILE_KINDS[lower])
        elif lower.endswith(".py") and not name.startswith(".") and lower not in SKIP_PYTHON_NAMES:
            candidates.append(name)

    limited = len(candidates) > MAX_PYTHON_FILES
    if limited:
        warn(".", f"Python entry scan limited to {MAX_PYTHON_FILES} files; paths only")
        candidates.sort(key=lambda n: n.lower() not in PYTHON_HINTS and not _is_test_name(n))
    mains = {"start": [], "test": []}
    standalone = not files.keys() & PROJECT_FILES["manifests"]
    for name in candidates[:MAX_PYTHON_FILES]:
        is_test = _is_test_name(name)
        try:
            source = _python_entry(files[name], standalone and is_test and name.lower() != "tests.py")
        except (OSError, SyntaxError, ValueError, RecursionError, MemoryError):
            warn(name, "invalid, unreadable or oversized Python source; path only")
            source = None
        if source:
            kind = "test" if is_test else "start"
            hint(name, kind, source)
            mains[kind].append((name, source))
        elif is_test or name.lower() in PYTHON_HINTS or f"test_{name}" in files or f"{files[name].stem}_test.py" in files:
            hint(name, "test" if is_test else "python")

    if limited or files.keys() & {"package.json", "pyproject.toml", "setup.cfg", "setup.py"}:
        return
    for kind, entries in mains.items():
        if kind == "test" and files.keys() & {"pytest.ini", "tox.ini"}:
            continue
        if len(entries) > 1:
            warn(".", f"multiple Python {kind} entries; paths only")
        elif entries:
            name, source = entries[0]
            if re.fullmatch(r"\w[\w.-]*\.py", name):
                add(kind, ["python", name], f"{name}#{source}")


def _commands(cwd, files, report, inherited):
    def add(kind, argv, source):
        report["commands"].append({"kind": kind, "cwd": cwd.as_posix(), "argv": argv,
                                   "source": (cwd / source).as_posix()})

    def warn(name, reason):
        report["warnings"].append(f"{(cwd / name).as_posix()}: {reason}")

    managers = {NODE_LOCKS[name] for name in files.keys() & NODE_LOCKS.keys()}
    scripts = {}
    if "package.json" in files:
        path = files["package.json"]
        try:
            node = _table(json.loads(path.read_text(encoding="utf-8-sig")))
            raw = _table(node.get("scripts", {}))
            if not all(isinstance(value, str) and value.strip() for value in raw.values()):
                raise ValueError("invalid scripts")
            if "packageManager" in node:
                managers.add(str(node["packageManager"]).partition("@")[0])
            scripts = raw
        except (OSError, ValueError, RecursionError):
            warn("package.json", "invalid or unreadable package manifest")
    manager = inherited
    if managers:
        manager = managers.pop() if len(managers) == 1 else None
        if manager not in NODE_LOCKS.values():
            manager = None
    for name in scripts:
        if re.fullmatch(r"(dev|start|serve|test|build|lint|typecheck)(?::[\w.-]+)*", name):
            add(name.split(":")[0], [manager, "run", name] if manager else None, f"package.json#scripts.{name}")
    if scripts and not manager:
        warn("package.json", "package manager unclear")

    pytest_source = "pytest.ini" if "pytest.ini" in files else None
    if "pyproject.toml" in files:
        import tomllib
        path = files["pyproject.toml"]
        try:
            py = tomllib.loads(path.read_text(encoding="utf-8-sig"))
            cli = _table(_table(py.get("project", {})).get("scripts", {}))
            tool = _table(py.get("tool", {}))
            if not all(re.fullmatch(r"\w[\w.-]*", name) and isinstance(target, str)
                       and re.fullmatch(r"\w+(?:\.\w+)*:\w+(?:\.\w+)*", target) for name, target in cli.items()):
                raise ValueError("invalid script")
            if "pytest" in tool:
                _table(tool["pytest"])
                pytest_source = "pyproject.toml#tool.pytest"
            for name in cli:
                add("start", [name], f"pyproject.toml#project.scripts.{name}")
        except (OSError, ValueError, RecursionError):
            warn("pyproject.toml", "invalid or unreadable Python manifest")
    if pytest_source:
        add("test", ["python", "-m", "pytest"], pytest_source)
    _discover_entries(cwd, files, report, add, warn)
    return manager


def project(root: pathlib.Path) -> dict:
    report = {"project_root": str(root), "empty": not any(root.iterdir()), "executed": False,
              "commands": [], "entrypoints": [], "warnings": [], **{k: [] for k in PROJECT_FILES | PROJECT_DIRS}}

    def inspect(pkg, files, dirs, manager=None):
        cwd = pkg.relative_to(root)
        for groups, entries in ((PROJECT_FILES, files), (PROJECT_DIRS, dirs)):
            for key, names in groups.items():
                report[key].extend((cwd / name).as_posix() for name in entries if name in names)
        if ".github" in dirs:
            _, github = _entries(dirs[".github"])
            if "workflows" in github:
                workflows, _ = _entries(github["workflows"])
                report["ci"].extend(p.relative_to(root).as_posix() for p in workflows.values()
                                    if p.suffix in {".yml", ".yaml"})
        return _commands(cwd, files, report, manager)

    # Inspect common package locations only, never recursively walk a workspace.
    files, dirs = _entries(root)
    manager = inspect(root, files, dirs)
    for name in ("frontend", "backend"):
        if name in dirs:
            inspect(dirs[name], *_entries(dirs[name]), manager)
    for name in ("apps", "packages"):
        if name in dirs:
            _, children = _entries(dirs[name])
            for child, pkg in children.items():
                if not child.startswith(".") and child not in {"node_modules", "venv", "vendor", "site-packages", "__pycache__"}:
                    inspect(pkg, *_entries(pkg), manager)
    if not report["empty"] and not report["commands"]:
        report["warnings"].append("No confirmed project commands; review project documentation or CI.")
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--project", type=pathlib.Path, metavar="PATH", help="只读项目线索与未执行的命令建议（JSON）")
    a = ap.parse_args(argv)

    if a.project is not None:
        try:
            data = project(a.project.resolve(strict=True))
        except (OSError, RuntimeError, ValueError) as exc:
            data = {"error": str(exc), "executed": False}
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 2 if "error" in data else 0

    d = collect()
    if a.json:
        print(json.dumps(d, ensure_ascii=False, indent=2))
        return 0

    print(f"仓库: {ROOT}")
    print()
    print(f"  脚本        {d['scripts']}")
    print(f"  测试文件    {d['test_files']}")
    print(f"  知识        {d['knowledge']}")
    print(f"  部署目标    {d['deploy_targets']}")
    print(f"  tracked     {d['tracked_files']}")
    print(f"  工作区脏    {d['working_tree_dirty']}")
    print(f"  最近一次运行 {d['last_evidence']}")
    print(f"  最近一次成功 {d['last_evidence_ok']}")
    print()
    print("**报数字前先跑这个，别凭记忆。**")
    return 0


if __name__ == "__main__":
    sys.exit(main())