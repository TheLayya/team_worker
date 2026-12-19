# Team Worker

这是给 AI 编码团队用的开源工程技能套件，聚焦真实写代码、排障、前端防踩坑、真机 QA、五轴评审、安全迁移与生产上线。

*An open-source engineering skill suite for AI coding teams — focused on real implementation, root-cause debugging, frontend UI craft, real-browser QA, five-axis review, safe migration, and production shipping.*

[30 秒安装](#30-秒跨平台安装) · [团队一键初始化](#团队一键初始化) · [8 项工程 Skill](#8-项模块化工程-skill) · [team-guard v4.0](#team-guard-v40-与-7-项提交前机检) · [附录：可选辅助工具](#附录可选辅助工具)

## 先按「规模 × 风险（Size × Stakes）」选路线

不是所有任务都需要拉团队或写规格文档。先按 **规模 × 风险** 分流（参考 [`BMAD-METHOD`](https://github.com/bmad-code-org/BMAD-METHOD)、[`superpowers`](https://github.com/obra/superpowers)、[`gstack`](https://github.com/garrytan/gstack) 与 [`agent-skills`](https://github.com/addyosmani/agent-skills)）：

| 路线 | 适用场景 | 执行方式 |
| --- | --- | --- |
| **直办 Direct** | 需求明确且低风险（文案、样式、小修、单文件小脚本） | 1 人直接实现 + 最小验证，**不写规格文档、不拉团队** |
| **单人聚焦 Focused Build** | 单一连贯功能、根因未知 bug、或任一高风险改动 | 最小规格 / ≤60s 只读探测，1 人垂直闭环 + 独立评审 |
| **多岗团队 Team** | 2+ 个独立子域、多端新项目、或需 QA/发布联验 | 按需调用 `init_team.py` 拉对应岗位 |

- **高风险覆盖（Stakes Override）**：涉及鉴权/资金/迁库/删除级联/线上写/共享契约，哪怕 2 行改动也禁止直办，必须走独立评审。
- **中途升档（Step-Up Mid-Task）**：直办途中若发现隐藏耦合或未明契约，立即停手升档。
- **`init_team.py` 仅在需要「多岗团队」时再初始化**，日常小改直接动手即可。

| AI 编码常见翻车点 | 加载本套件后如何兜底 |
| --- | --- |
| 不看仓库和契约直接开写，改完丢字段或漏边界 | `spec-before-code`：先钉住用户入口、状态矩阵、跨视图口径与保字段/删除级联 |
| 写同义反复的假单测、用 mock 糊弄或偷加 skip | `tdd-vertical` + `verify_ready.py`：公共边界红→绿→重构，拦截未标注测试跳过 |
| 不复现就盲猜改代码、把环境/CORS 错甩锅给外部 | `systematic-debugging`：≤60s 只读边界探测、多层隔离、查全共享调用方后一次修根 |
| 前端充斥技术黑话、吞报错、手机端溢出或弹窗点不动 | `frontend-ui-craft` + `real-browser-qa`：真实用户文案、诚实报错、1280/1440/390x844 真机实点 |
| 评审只读作者总结、沿用旧单禁改清单漏掉真 bug | `bug-hunting-review`：按当前单范围执行五轴猎 bug 独立 Diff 评审 |
| 迁移留死代码、删库漏对账、上线漏查 CORS/TLS | `safe-migration-cleanup` + `production-shipping`：引用闭包、建新必拆旧、依赖预检与公网冒烟 |

## 30 秒跨平台安装

只需要 Python 3.11+（纯标准库，零额外依赖）。安装器自动识别 `~/.agents/skills`、`~/.claude/skills`、`~/.codex/skills`，并对符号链接 / 目录联接去重（不会重复写入同一物理目录）；卸载只清理清单（`.team-worker-skills.json`）内受管 Skill，绝不触碰你已有的自定义 Skill。

```sh
# 1. 克隆仓库
git clone https://github.com/TheLayya/team_worker.git
cd team_worker

# 2. 一键安装全部 8 项工程 Skill（自动探测宿主技能目录并去重）
python scripts/install_dev_skills.py --apply

# 3. 或按岗位预设精简安装：
#    all | lead | architect | frontend | backend | reviewer | qa | ux | devops | infra
python scripts/install_dev_skills.py --apply --role backend
python scripts/install_dev_skills.py --apply --role frontend

# 4. 只读校验完整性与漂移（有漂移退出码 1，全部一致退出码 0）
python scripts/install_dev_skills.py --check

# 5. 安全卸载（仅移除本套件清单管理的 Skill，保留自有 Skill）
python scripts/install_dev_skills.py --uninstall
```

常见可选参数：`--home <目录>` 覆盖用户主目录、`--target <目录>` 显式指定目标目录、`--json` 输出机器可读报告。

> 不想安装到全局目录？也可以直接把 [`SKILL.md`](SKILL.md) 或对应 `skills/<name>/SKILL.md` 的内容交给你的编程助手读取。

## 团队一键初始化

仅在需要「多岗团队（Team）」协作时再运行；小改走「直办 Direct」，无需拉团队。

想要一次配齐 **8 项工程 Skill + 多岗位子代理**？使用 [`scripts/init_team.py`](scripts/init_team.py) 搭配 [`agents/`](agents/) 下的 8 个通用岗位模板（说明见 [`agents/README.md`](agents/README.md)）：`core` 预设包含 6 岗（`architect`、`frontend`、`backend`、`reviewer`、`qa`、`devops`），`full` 预设额外包含 `ux` 与 `infra` 共 8 岗。

```sh
python scripts/init_team.py --apply                          # 全局安装 8 项技能 + core 6 岗子代理
python scripts/init_team.py --apply --preset full            # 全部 8 岗（含 UX / Infra）
python scripts/init_team.py --apply --scope project          # 仅装进当前仓库 .claude/.codex/.agents
python scripts/init_team.py --check --preset full            # 只读校验技能、TOML 解析与漂移
python scripts/init_team.py --uninstall                      # 仅卸载受管文件，保留自定义子代理
```

生成的多宿主布局：

- **Claude Code**：`.claude/agents/<role>.md`（或 `~/.claude/agents/<role>.md`）
- **Codex CLI**：`.codex/agents/<role>.toml`（或 `~/.codex/agents/<role>.toml`，`reviewer` 固定 `sandbox_mode = "read-only"`，不硬编码模型名以便继承会话模型）
- **通用宿主**：`.agents/agents/<role>.md`（或 `~/.agents/agents/<role>.md`）
- **多 Bot 宿主**：自动按 `bot.json` 名称动态扫描缺失岗位，并支持 `--sync-bots`（绝不覆盖已有 `SOUL.md`）；受管文件记录在 `.team-worker-agents.json`，`--uninstall` 不影响自定义子代理。

## 8 项模块化工程 Skill

全部 Skill 均位于 `skills/` 下，零依赖 Markdown、无宿主锁定、无 `disable-model-invocation` 限制。上游开源实践致谢与许可证（MIT / Apache-2.0）见 [`skills/UPSTREAM.md`](skills/UPSTREAM.md)。

| Skill | 核心用途 | 何时触发 | 推荐岗位预设 |
| --- | --- | --- | --- |
| [`spec-before-code`](skills/spec-before-code/SKILL.md) | 写代码前钉住最小规格、用户入口、状态矩阵、跨视图口径、编辑保字段与删除级联原子性 | 新功能开发、前后端联调、垂直切片（DB→API→UI）拆解、持久化结构修改 | `lead`, `architect`, `backend`, `ux` |
| [`tdd-vertical`](skills/tdd-vertical/SKILL.md) | 公共边界红→绿→重构 TDD，拒同义反复与假 mock、严禁跳过测试，缺运行时走容器真编测 | 开发新功能、修 bug、单测/集成测试 | `frontend`, `backend`, `qa` |
| [`systematic-debugging`](skills/systematic-debugging/SKILL.md) | 根因优先四步法：≤60s 只读边界探测、多层隔离、紧反馈红灯复现、查全共享调用方后一次修根 | 排查 bug、线上故障、接口报错、超时、CORS/网络异常、flaky test | `architect`, `frontend`, `backend`, `qa`, `devops`, `infra` |
| [`frontend-ui-craft`](skills/frontend-ui-craft/SKILL.md) | 面向真实用户、无技术黑话、诚实报错、多端自适应且保存不丢字段的生产级前端 UI | 页面、弹窗、抽屉、表格、表单、390x844/1280/1440/1920 排版、静态包发布 | `frontend`, `ux` |
| [`real-browser-qa`](skills/real-browser-qa/SKILL.md) | 真实数据克隆隔离环境里用 Playwright/Chrome DevTools 逐按钮、多视口验证交互与持久化 | 前端/全栈交付验收、UI 回归、控制台零报错与业务数值一致性 | `frontend`, `qa` |
| [`bug-hunting-review`](skills/bug-hunting-review/SKILL.md) | 五轴猎 bug 独立 Diff 评审（严格按当前单范围、不沿用旧单禁改清单），核查口径/级联/吞错/安全/测试 | code review、评审 Diff、合入前把关、异构模型复核 | `reviewer` |
| [`safe-migration-cleanup`](skills/safe-migration-cleanup/SKILL.md) | 全仓静态引用闭包（禁假排除名单）、建新必拆旧、幂等 dry-run/apply 迁移、磁盘与写静默门禁、对账与回滚演练 | migration、refactor、legacy cleanup、删除死代码、生产数据切流 | `architect`, `backend`, `devops`, `infra` |
| [`production-shipping`](skills/production-shipping/SKILL.md) | 外部依赖预检（TLS SAN、对象存储 CORS 主站/分站 OPTIONS、令牌权限、回滚镜像）、静态缓存核验与公网冒烟 | deploy、release、上线部署、热更新、配置切换 | `devops`, `infra` |

### 4 句可直接复制的日常用法

- 「给订单页加个只看待付款，先按 `spec-before-code` 对齐状态矩阵和翻页计数，再走 `tdd-vertical` 改完并告诉我怎么试。」
- 「上传参考图报错，按 `systematic-debugging` 先做 60 秒只读定位，别猜原因也别乱改代码。」
- 「按 `bug-hunting-review` 只读评审当前分支 Diff，重点查吞错、跨视图口径和保存是否丢字段。」
- 「上线前按 `production-shipping` 预检 TLS、主站/分站 CORS OPTIONS、回滚镜像，部署后跑公网冒烟。」

## team-guard v4.0 与 7 项提交前机检

配套的 [`hooks/team_guard.py`](hooks/team_guard.py)、[`scripts/install_hooks.py`](scripts/install_hooks.py) 和 [`scripts/verify_ready.py`](scripts/verify_ready.py) 为 Claude Code、Codex 与 Antigravity 提供跨平台工程红线防护，并在 SessionStart / SubagentStart 提醒按任务激活上述 8 项工程 Skill：

- **编码与写入防坑**：拦 PowerShell `Set-Content` / `Out-File` / `Add-Content` 写代码或文档；PostToolUse、`git commit` 与 `verify_ready.py` 统一校验 UTF-8 无 BOM、纯 LF、UTF-8/GBK 双重编码乱码与 JSON 语法（测试夹具可标 `team-guard: allow-mojibake`）。
- **全局 Git 链式钩子与审批诚实检测**：支持接管全局 Git `pre-commit` / `pre-push` 链式钩子（不覆盖已有项目钩子，可用 `--no-git-hooks` 跳过），对 Codex `/hooks` 审批状态做诚实检测，避免未生效时假报已保护。
- **防奖赏作弊与 Git 安全**：拦 `--no-verify`/`-n`、裸 `--force`/`-f`、`main`/`master` 强推、脏工作区破坏性 `reset`/`clean`，以及未标注 `team-guard: allow-skip` 的新增测试跳过和 `@ts-nocheck`。

```sh
# 挂载工程红线 Hook（仅作用于检测到的宿主，保留既有用户 Hook）
python scripts/install_hooks.py --apply
python scripts/install_hooks.py --check
python scripts/install_hooks.py --uninstall

# 查看/重置隐私安全拦截统计（不记录命令/路径/提示词正文）
python hooks/team_guard.py --stats

# 临时旁路单次拦截
TEAM_GUARD=off <你的命令>
```

审前 / 提交前运行独立机械检查（纯标准库，共 7 项检查，发现阻塞返回退出码 `1`）：

```sh
python -X utf8 -B scripts/verify_ready.py . --json
```

| # | 检查项 | 说明 |
| --- | --- | --- |
| 1 | `utf8_and_mojibake` | UTF-8 BOM、双重编码乱码检测（支持 `team-guard: allow-mojibake` 豁免测试夹具） |
| 2 | `conflicts_and_whitespace` | 合并冲突标记与行尾空白检查 |
| 3 | `compile_and_lint` | 改动文件的语法、JSON 解析与本地 Lint/类型检查 |
| 4 | `frontend_bundle_sync` | 前端源码改动时提示受跟踪静态构建产物是否同步更新 |
| 5 | `audit_artifacts` | 拦截 `SHA256SUMS`、`docs/reports/`、`evidence/` 等计划外过程审计产物 |
| 6 | `test_integrity` | 拦截未标注 `team-guard: allow-skip` 的新增测试跳过与 `@ts-nocheck` |
| 7 | `error_swallowing_risks` | **非阻塞提醒（warn）**：扫描空 `catch {}` 与裸 `except: pass`（可标 `team-guard: allow-empty-catch`） |

## 仓库核心结构

```text
SKILL.md                        给 AI 编程助手的总入口规程
skills/                         8 项零依赖模块化工程 Skill 与 UPSTREAM.md（开源许可致谢）
agents/                         8 个多岗位子代理模板与 README.md
hooks/team_guard.py             team-guard v4.0 工程红线 Hook 主引擎
scripts/init_team.py            跨平台一键初始化 8 项技能与多岗位子代理
scripts/install_dev_skills.py   跨平台 8 项工程 Skill 安装/角色预设/核验/卸载器
scripts/install_hooks.py        跨平台 team-guard Hook 与 Git 链式钩子安装器
scripts/verify_ready.py         7 项提交前机械检查（纯标准库，支持 --json）
tests/                          随包单元与集成测试（含 test_init_team.py 与 test_install_dev_skills.py）
```

## 附录：可选辅助工具

以下工具不是日常开发必经步骤，仅在需要盘点文档、预检并发写入冲突、汇总周评审或运行格式校验时按需使用：

- `scripts/status.py`：查看仓库状态或只读定位用户项目入口线索（也可通过 `bash run project` / `.\run.cmd project` 调用）。
- `scripts/root_triage.py`：只读盘点 Markdown 分类、重复线索与体积提示。
- `scripts/dispatch_check.py`：多人/多 Agent 并行前用 `--scopes` 预检声明的写入路径是否重叠。
- `scripts/team_review.py`：按真实任务证据校验周评审 / 月度汇总 JSON（不代替运行产品）。
- `scripts/customer_signoff.py`：离线校验客户签收记录格式（不验证身份或真实性）。
- `scripts/pytest_vitest_json.py`：把 `pytest` 报告转换为 Vitest JSON 格式。
- `templates/`：可选协作卡与状态模板（`dispatch-brief.md`、`AGENTS.md`、`PRODUCT-STATUS.md`）。
- `role-tools/`：10 个纯第一方正则校验器（`checks.json` + 说明，详见 `role-tools/README.md`）。

## 本地自检

```sh
# 1. 7 项机械门禁
python -X utf8 -B scripts/verify_ready.py . --json

# 2. 全量随包测试（需已安装 pytest）
python -X utf8 -B -m pytest -p no:cacheprovider tests -q
```

## 致谢与许可

8 项模块化工程 Skill 适配自公开开源实践（MIT / Apache-2.0），详细来源与致谢见 [`skills/UPSTREAM.md`](skills/UPSTREAM.md)。本套件核心方法坚持：先查复用再动手、单人垂直闭环、深模块浅接口、按 Diff 缩放独立复核、用真实用户路径而非形式文档证明交付。
