# Team Worker

面向 AI 编程助手的工程交付 Skill：让需求从调研、实现、验证到复盘都可复现，适合单人开发与多 Agent 协作。

*An engineering delivery skill for AI coding agents — research before coding, isolate edits, verify real user paths, and improve from real tickets.*

[安装与触发](#30-秒安装与触发) · 打开你的项目，试问：“用 production-project 找到测试入口，先别改代码。”

| AI 常见翻车点 | 加载 `production-project` 后如何避免 |
| --- | --- |
| 不看现有代码和生态，直接从零造轮子 | **先查复用，不重复造轮子**：动手前先核对现有仓库、已装工具和成熟开源方案，只补最小缺口 |
| 多 Agent 或多人并行改同一文件，互相覆盖 | **提前检查哪些文件会改重**：开工前在协作卡声明各自写入路径，用脚本预检文件范围冲突 |
| 只改代码或只过单测就宣称“做好了” | **按真实用户操作验证**：从用户入口跑通主流程和异常边界，交付时附启动方式、实测结果与未测项 |
| 踩过的坑口头总结完，下周原样重演 | **独立复核与周复盘**：请另一人在同一版本复测，每周按真实工单沉淀下一次能直接检查的动作 |

## 核心工作流

**单人开发**和**多 Agent / 多人团队**都能用这套流程：单人开发走完调研、实现与自测闭环，团队协作在此基础上叠加不重叠分工、独立复核与周复盘：

1. **先调研复用**：先读目标项目入口、依赖配置与已有实现，核对成熟库或现成能力，确定最小改动边界。
2. **明确验收与不重叠分工**：先用具体输入和可观察结果定义“怎么算做好”；需要并行时写清每人只改哪些文件，并先约定接口与状态契约。
3. **真实路径实现与验证**：沿着真实用户入口完成改动，跑通正常路径和常见边界（刷新持久化、空态、分页重置、接口失败重试等），记录实跑命令与结果。
4. **独立复核与带教（团队协作）**：由未参与改动的另一人在同一版本重跑关键场景；发现遗漏时先由经办人定位原因、带教者补齐盲区，修复后按最终版本重验。
5. **按真实工单周复盘**：每周挑选有代表性的返工或成功拦截，提炼 1–3 条真正改变下次做法的检查项，带进下一单验证是否有效。

> **单人自测 vs. 团队独立复核**：单人使用时，由同一个助手按顺序走完“调研 → 实现 → 自测 → 交付说明”即可，并将验证结论如实标为**自测**；多人或多 Agent 协作时，再由未参与改动的另一人做**独立复核**，无需额外编排平台。

## 30 秒安装与触发

仓库名为 `team_worker`，里面提供的 Agent Skill 名为 **`production-project`**（见 [SKILL.md](SKILL.md) 头部 `name: production-project`），建议克隆时直接使用目录名 `production-project`。

### 选择你的宿主

- **Claude Code**（全局生效或仅对当前项目生效二选一）：

```bash
# 全局生效
git clone https://github.com/TheLayya/team_worker.git ~/.claude/skills/production-project
# 或先进入你的目标项目根目录（仅对当前项目生效）：
git clone https://github.com/TheLayya/team_worker.git .claude/skills/production-project
```

- **支持 `.agents/skills/` 的助手**（如 Codex、Cursor、Antigravity 等支持该标准目录的宿主）：

```bash
# 先进入你的目标项目根目录（仅对当前项目生效）：
git clone https://github.com/TheLayya/team_worker.git .agents/skills/production-project
# 或安装到用户级目录（全局生效）：
git clone https://github.com/TheLayya/team_worker.git ~/.agents/skills/production-project
```

> 部分工具或版本也使用各自技能目录（如 `.cursor/skills/`、`~/.codex/skills/`），按所用宿主的 Skills 目录放置并确认能发现 `production-project` 即可。

- **不支持 Skill 的助手**：无需配置技能目录，直接把 [SKILL.md](SKILL.md) 附进对话，或让助手读取本地下载的 `SKILL.md` 文件即可。

安装完成后，在助手里打开**你的目标业务项目**（不要把 Skill 目录当作项目目录），直接用自然语言触发即可。

### 4 句可直接复制的日常触发示例

- **新需求**：
  > 用 production-project 给当前项目的任务列表页加上“按状态筛选”和关键词搜索，刷新页面后条件不丢，做完告诉我怎么启动和验收。
- **修 bug**：
  > 用 production-project 修复登录过期后接口返回 401 时页面白屏的问题：先复现，补一条回归测试，再把复现和修复后的结果发我。
- **只调研不动代码**：
  > 用 production-project 先调研这个仓库怎么接入 CSV 导出，比较现有依赖和成熟库方案，给出推荐与最小改动范围，先别改代码。
- **周复盘**：
  > 用 production-project 复盘我附上的本周工单和复核记录，提炼 1 条最值得改的流程动作并给出下一单的检查条件，不修改项目代码。

## 效果对比

以一个常见需求为例：**给现有任务列表页加“状态筛选”，并修复切换筛选后分页没有回到第 1 页的问题**。

| 维度 | 普通助手直接改 | 使用 `production-project` 交付 |
| --- | --- | --- |
| 改动前 | 直接新建前端本地过滤逻辑，忽略现有分页接口 | 先读列表页组件、路由和 `/api/tasks` 接口，直接复用后端筛选与 URL 查询参数 |
| 验证方式 | 只确认按钮能点、代码编译通过 | 实跑“选状态 → 切回第 1 页 → 刷新保留筛选 → 无数据空态 → 接口 500 提示并重试” |
| 交付输出 | “已完成状态筛选和分页修复” | 给出改动文件、本地启动与试用步骤、实跑命令与输出，以及明确标出的未测项（如移动端窄屏待验） |

## 仓库里有什么

本仓库共 56 个文件，包含核心文件与模板、8 个可选工具脚本、10 个岗位校验器、可选的工程红线 Hook（`hooks/`）以及随包测试（`tests/`）。

### 核心文件

- [SKILL.md](SKILL.md) — `production-project` 主技能正文，覆盖调研复用、开发实现、多人协作、验证交付与周复盘。
- [templates/dispatch-brief.md](templates/dispatch-brief.md) — 本地团队协作卡模板，用于约定目标、写入范围、接口契约与验收口径。
- [run](run) / [run.cmd](run.cmd) — Bash 与 Windows PowerShell 的本地快捷入口（查看子命令：`bash run help` 或 `.\run.cmd help`）。
- [templates/AGENTS.md](templates/AGENTS.md) — 项目级工程协作契约模板；放到目标项目根目录后，会在会话启动时自动注入。
- [templates/PRODUCT-STATUS.md](templates/PRODUCT-STATUS.md) — 项目状态矩阵与完成门槛模板；放到目标项目根目录或 `docs/PRODUCT-STATUS.md` 后会自动注入。

### 8 个可选随包脚本（`scripts/`）

使用 Skill 本身无需 Python；核心脚本仅用 Python 3.12 标准库，运行测试和生成 Vitest JSON 需安装 `pytest`。

| 脚本 | 用途 | 快捷入口 / 常用参数 |
| --- | --- | --- |
| [scripts/status.py](scripts/status.py) | 只读探测陌生项目结构、入口与建议命令，或查看本 Skill 状态 | `run project [dir]`、`run status` |
| [scripts/dispatch_check.py](scripts/dispatch_check.py) | 预检协作卡的写入路径是否重叠，或核对派单必填字段 | 必填字段：`run dispatch <brief\|->`；写入冲突：直调 `scripts/dispatch_check.py --scopes <文件>`（见下方自检 1） |
| [scripts/root_triage.py](scripts/root_triage.py) | 接手项目时只读盘点目录结构与 Markdown 文档分布 | `run audit [dir]` |
| [scripts/team_review.py](scripts/team_review.py) | 校验并汇总周度 / 月度复盘 JSON 记录，支持输出模板 | `--input <file>`、`--dir <dir> --summary`、`--template` |
| [scripts/customer_signoff.py](scripts/customer_signoff.py) | 离线检查签收记录 JSON 的字段完整性 | `python -I -S -X utf8 -B scripts/customer_signoff.py <record.json>`（Bash 亦可用 `bash run signoff <record.json>`，Windows 请直调脚本） |
| [scripts/pytest_vitest_json.py](scripts/pytest_vitest_json.py) | 将 `pytest` 结果转换为 Vitest JSON 格式（默认生成 `.acceptance/pytest-report.json`） | `python -X utf8 -B -m pytest -p no:cacheprovider -p scripts.pytest_vitest_json tests -q` |
| [scripts/install_hooks.py](scripts/install_hooks.py) | 为 Claude Code、Codex、Antigravity 安装 / 检查 / 卸载工程红线 Hook，并默认挂载跨平台标准 Git `pre-commit`/`pre-push` 链式钩子（`--check` 诚实检测 Codex `/hooks` 审批态，支持 `--no-git-hooks`） | `python scripts/install_hooks.py --apply` / `--check` / `--uninstall`；`TEAM_GUARD=off` 旁路 |
| [scripts/verify_ready.py](scripts/verify_ready.py) | 独立审前 / 提交前 7 项机检：BOM/UTF-8 与 GBK 双重乱码（源码与测试一视同仁）、冲突标记、语法/JSON/编译与本地 `oxfmt`/`oxlint`、前端静态产物同步、禁用审计产物、第 6 项 `test_integrity`（防新增未标注 test skip / `@ts-nocheck`），以及第 7 项非阻断告警 `error_swallowing_risks`（检出新增空 `catch` / 裸 `except: pass`，支持 `team-guard: allow-empty-catch`） | `python -X utf8 -B scripts/verify_ready.py [dir] [--base <ref>] --json` |

### 可选：工程红线 Hook（`hooks/`，v4.0）

`hooks/team_guard.py`、`scripts/verify_ready.py` 与 `scripts/install_hooks.py` 可选启用，为 Claude Code、Codex、Antigravity 提供统一的 `PreToolUse`、`PostToolUse` 与 `SessionStart` / `SubagentStart` 护栏，安装器只在检测到的宿主上生成 wrapper，不改动既有用户 Hook：

- **统一 UTF-8 无 BOM 写入**：拦截 Windows PowerShell 的 `Set-Content`、`Out-File`、`Add-Content` 写代码或文档，统一使用 UTF-8 无 BOM（纯 LF）写入，避免引入 BOM 或 GBK 乱码。
- **源码与测试一视同仁的质量门禁**：`PostToolUse`、`git commit` 与 `verify_ready.py` 对源码及测试文件统一检查 UTF-8 BOM、UTF-8→GBK 双重编码乱码、JSON 语法、Python 语法/冲突标记、本地 `oxfmt`/`oxlint`（及 `ruff`/`gofmt`/`biome`/`eslint`，可用 `TEAM_GUARD_AUTOFIX=off` 关闭自动格式化）与前端受跟踪静态产物同步；v3.1 新增基于 `gb18030 -> utf-8` 往返算法校验的短 UI 中文乱码拦截（对简/繁/日文零误报，直接还原疑似原词），刻意构造的乱码测试夹具支持行级 `team-guard: allow-mojibake`。
- **防奖赏作弊（Reward Hacking）与 Git 安全**（参考 `karanb192/claude-code-hooks`）：拦截 `git commit --no-verify` / `-n`、裸 `git push --force` / `-f`、`main`/`master` 强推、脏工作区破坏性 `git reset --hard` / `checkout --` / `restore` / `clean -f`，以及未标注 `team-guard: allow-skip` 的新增 test skip / `@ts-nocheck`（对应 `verify_ready.py` 第 6 项 `test_integrity`）。
- **防高危绕过与误操作**：禁止用 `sqlite3`/`psql`/`mysql` 裸写加密或鉴权敏感字段、拦截命令行转义破坏控制字符（`\a`/`\b`）导致的截断、拦住计划外形式审计产物与多层嵌套派单。
- **标准 Git 链式钩子与诚实审批检测（v4.0）**：`install_hooks.py --apply` 默认同时安装跨平台标准 Git `pre-commit` / `pre-push` 链式钩子（补齐部分 CLI 跳过未审批 Hook 的盲区，链式保留仓库原有 `.git/hooks/*` 与 `previous_git_hooks_path`，支持 `--no-git-hooks` 关闭，测试用 `GIT_CONFIG_GLOBAL` 隔离）；`--check` 诚实核验 Codex `/hooks` 审批态（绝不伪造 `trusted_hash`）。
- **静默吞错告警（v4.0）**：`verify_ready.py` 新增第 7 项非阻断告警 `error_swallowing_risks`，检出新增空 `catch` 与裸 `except: pass`（确需忽略时标注 `team-guard: allow-empty-catch`）。
- **隐私安全本地遥测与诊断统计**（参考 `disler/claude-code-hooks-multi-agent-observability`）：本地记录命中规则与耗时分位，默认不记录敏感路径、命令或提示词正文；`--stats` 新增 `diagnostics`（如 `codex_zero_events`、高旁路率、高 p95 延迟）并支持 `--reset`。
- **会话上下文与交付经验注入**：启动时自动读取目标项目根目录 `AGENTS.md`、`PRODUCT-STATUS.md`（参考 `templates/`）与轻量代码符号地图，提醒关键交付习惯（状态类产品大版本签收前克隆真实数据至隔离容器，按 `1280/1440` 桌面与 `390x844` 移动端全按钮点穿增删改与到期/离线清理并断言零 4xx/5xx 与零控制台报错；UI 核验弹窗/抽屉可见性与新资源包生效；核心交付必跑真实用户链路；多源或目标侧抓包确认前不甩锅外部防火墙；优先复用本机缓存而非重装依赖；独立评审与复用评审会话须严格按本单 Diff 与范围独立判责，不沿用前单禁改清单且不重跑重型浏览器套件）。

```sh
python scripts/install_hooks.py --apply      # 生成 wrapper 并挂载
python scripts/install_hooks.py --check      # 只读核对是否就绪
python scripts/install_hooks.py --uninstall  # 卸下 team-guard，保留用户 Hook
python -X utf8 -B scripts/verify_ready.py . --json       # 独立运行 7 项审前 / 提交前机检
python hooks/team_guard.py --stats [--json] [--reset]    # 查看或重置隐私安全本地遥测统计
TEAM_GUARD=off <命令>                        # 临时旁路本次拦截
```

`--home`、`--os windows|posix`、`--hosts`、`--no-git-hooks` 可覆盖默认行为；随包测试在临时目录自建 wrapper 并用 `GIT_CONFIG_GLOBAL` 隔离，不触碰真实宿主配置。

### 10 个岗位校验器（`role-tools/`）

每个目录包含第一方 Python 校验脚本与中文说明（多数附 `checks.json` 判据，详见 [role-tools/README.md](role-tools/README.md)）：

| 目录 | 校验器 | 检查重点 |
| --- | --- | --- |
| `api-designer` | `contract_lint.py` | 类型、必填、错误码、幂等、PII |
| `architecture-decision-records` | `adr_validator.py` | 文件名、章节、状态 |
| `building-accessible-ui` | `a11y_lint.py` | 对比度、标签、键盘、焦点 |
| `devops-rollout-plan` | `rollout_lint.py` | 灰度、指标、触发、责任人、发布/回滚 |
| `evidence-review` | `evidence_lint.py` | 命令、回显、声称、局限 |
| `impeccable` | `ui_review.py` | 对比度、焦点、间距、文案 |
| `network-engineering` | `net_plan_lint.py` | 地址、路由、冗余、回滚 |
| `to-tickets` | `ticket_splitter.py` | 负责人、验收、范围、目标 |
| `usage-billing-review` | `billing_lint.py` | 计量、单位、边界、免费额度 |
| `webapp-testing` | `web_test_plan.py` | 步骤、预期、未覆盖、复现 |

参数边界：`architecture-decision-records/adr_validator.py` 仅接受目录路径，其余 9 个校验器支持单文件或目录。下方命令中尖括号 `<...>` 为占位符，实际使用时请替换为对应路径：

```bash
# 通用写法（退出码 0 = 全部合格，1 = 存在未通过项或目标缺失）
python -X utf8 -B role-tools/<role>/<validator>.py <目标文件或目录> --json

# 可直接复制运行的示例：查看接口契约校验器用法（退出码 0）
python -X utf8 -B role-tools/api-designer/contract_lint.py --help
```

> 对不含对应判据字段的文档（例如仓内的 `templates/dispatch-brief.md`）运行时，校验器会如实返回 `verdict: "needs_fix"`（退出码 `1`）并在 JSON 中列出缺失项。

## 本地自检与说明

在仓库根目录可直接运行以下两条命令验证随包工具与测试（若系统命令为 `python3`，替换开头的 `python`）：

```bash
# 1. 写入范围冲突检查（仅需 Python 标准库，只读）
python -I -S -X utf8 -B scripts/dispatch_check.py --scopes templates/dispatch-brief.md

# 2. 运行独立审前 / 提交前机械检查（仅需 Python 标准库，输出 JSON）
python -X utf8 -B scripts/verify_ready.py . --json

# 3. 运行全量随包测试（需已安装 pytest；也可用 bash run test 或 .\run.cmd test）
python -X utf8 -B -m pytest -p no:cacheprovider tests -q
```

本仓库全部内容为纯本地第一方文件，不依赖外部云服务，也不会自动修改远端仓库或创建后台定时任务。
