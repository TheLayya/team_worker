---
name: production-project
description: '面向 AI 编码团队的开源工程技能套件，聚焦真实写代码、排障、前端防踩坑、真机 QA、五轴评审、安全迁移与生产上线。用户说“帮我做个功能”“修这个 bug”“评审这个 Diff”“跑真机验收”“做数据迁移”“准备上线部署”或“先调研方案，别改代码”时使用。'
---

## 第 0 步：先按「规模 × 风险（Size × Stakes）」选路线

动手前先判断两轴：**改多大 / 需求有多清晰** × **改错有多疼**。参考 [`bmad-code-org/BMAD-METHOD`](https://github.com/bmad-code-org/BMAD-METHOD)、[`obra/superpowers`](https://github.com/obra/superpowers)、[`garrytan/gstack`](https://github.com/garrytan/gstack) 与 [`addyosmani/agent-skills`](https://github.com/addyosmani/agent-skills)：

| 路线 | 适用场景 | 最小动作与人数 | 是否拉团队 / 独立评审 |
| --- | --- | --- | --- |
| **直办 Direct** | 需求明确且**低风险**（改文案、修样式、用户已定改法的小修、默认值明显的单文件小脚本） | 1 人直接改码 + 跑最小验证，报清默认取值 | **否**（不写规格文档，不拉团队/子代理） |
| **单人聚焦 Focused Build** | 单一连贯功能、根因未知的 bug、或任一**高风险**改动 | 先钉最小规格或 ≤60s 只读探测，1 人垂直闭环实现与测试 | 功能/高风险改动需 1 位独立上下文看 Diff |
| **多岗团队 Team** | 2+ 个无共享状态独立子域、多端新项目、或需 QA/发布联验的切换上线 | 先对齐契约与写集隔离，按需拉对应岗位 | **按需拉岗**（`init_team.py` 仅在此路线使用） |

- **高风险覆盖（Stakes Override）**：哪怕只有 2 行改动，只要涉及鉴权/权限、资金/账本、数据库迁移、删除级联、线上写或跨模块共享契约，**禁止走直办**，至少走单人聚焦 + 独立评审（及备份/回滚预案）。
- **中途升档（Step-Up Mid-Task）**：直办途中一旦发现隐藏耦合、未明契约或多模块牵连，立即停手明说，升档到单人聚焦或多岗团队，不硬糊弄。
- `init_team.py` 仅在需要「多岗团队」时再初始化，小改无需拉团队。

# 开发优先：11 项模块化工程 Skill 主入口

本套件聚焦**真实软件开发与可验证交付**。接到任务后，按场景优先激活 [`skills/`](skills/) 下对应的零依赖工程 Skill（上游开源致谢与 MIT/Apache-2.0 许可证见 [`skills/UPSTREAM.md`](skills/UPSTREAM.md)）：

| Skill | 核心用途 | 何时触发 | 推荐岗位预设 |
| --- | --- | --- | --- |
| [`spec-before-code`](skills/spec-before-code/SKILL.md) | 写代码前钉住最小规格、用户入口、状态矩阵、跨视图口径、编辑保字段与删除级联原子性 | 新功能、前后端联调、垂直切片（DB→API→UI）拆解、持久化结构变更 | `lead`, `architect`, `frontend`, `backend`, `ux` |
| [`tdd-vertical`](skills/tdd-vertical/SKILL.md) | 公共边界红→绿→重构 TDD，拒同义反复与假 mock、严禁跳过测试，缺运行时走容器真编测 | 新功能、修 bug、单测/集成测试 | `frontend`, `backend`, `qa` |
| [`systematic-debugging`](skills/systematic-debugging/SKILL.md) | 根因优先四步法：≤60s 只读边界探测、多层隔离、紧反馈红灯复现、查全共享调用方后一次修根 | bug 排查、线上异常、超时、CORS/网络报错、flaky test | `architect`, `frontend`, `backend`, `reviewer`, `qa`, `devops`, `infra` |
| [`frontend-ui-craft`](skills/frontend-ui-craft/SKILL.md) | 面向真实用户、无技术黑话、诚实报错、多端自适应且保存不丢字段的生产级前端 UI | 页面、弹窗、抽屉、表格、表单、390x844/1280/1440/1920 排版 | `frontend`, `ux` |
| [`real-browser-qa`](skills/real-browser-qa/SKILL.md) | 真实数据克隆隔离环境里用 Playwright/Chrome DevTools 逐按钮、多视口验收交互与持久化 | 前端/全栈交付验收、UI 回归、控制台零报错与业务数值一致性 | `frontend`, `qa` |
| [`bug-hunting-review`](skills/bug-hunting-review/SKILL.md) | 五轴猎 bug 独立 Diff 评审（严格按当前单范围、不沿用旧单禁改清单） | code review、合入前把关、异构模型复核 | `reviewer` |
| [`safe-migration-cleanup`](skills/safe-migration-cleanup/SKILL.md) | 全仓静态引用闭包（禁假排除名单）、建新必拆旧、幂等 dry-run/apply 迁移、对账与回滚演练 | migration、refactor、legacy cleanup、删除死代码、数据切流 | `architect`, `backend`, `devops`, `infra` |
| [`production-shipping`](skills/production-shipping/SKILL.md) | 外部依赖预检（TLS SAN、对象存储 CORS OPTIONS、令牌权限、回滚镜像）与公网冒烟 | deploy、release、上线部署、热更新、配置切换 | `devops`, `infra` |
| [`greenfield-bootstrap`](skills/greenfield-bootstrap/SKILL.md) | 0→1 新项目开局：产品脊柱、主流稳健技术栈、共享契约单源、步行骨架与第一天工程底座 | 新项目立项、从零搭骨架、新建全栈应用 | `lead`, `architect`, `ux` |
| [`async-integration-craft`](skills/async-integration-craft/SKILL.md) | 对象存储直传与回源 Range 播放、确定性 4xx vs 504、异步状态机对账、支付幂等与切流角色映射 | 异步任务、媒体上传播放、第三方支付/API 集成、账号切流 | `architect`, `backend`, `frontend`, `devops`, `infra` |
| [`compound-learning`](skills/compound-learning/SKILL.md) | 把非平凡根因与排雷经验沉淀至目标仓 `docs/solutions/` 与 `AGENTS.md`，定期为个人记忆做减法 | 任务复盘、经验沉淀、预防记忆膨胀 | `lead`, `architect`, `frontend`, `backend`, `qa`, `ux`, `devops`, `infra` |

跨平台一键安装（自动识别 `~/.agents/skills`、`~/.claude/skills`、`~/.codex/skills`，对符号链接/目录联接去重，卸载只删受管清单）：

```sh
python scripts/install_dev_skills.py --apply                 # 安装全部 11 项
python scripts/install_dev_skills.py --apply --role backend  # all|lead|architect|frontend|backend|reviewer|qa|ux|devops|infra
python scripts/install_dev_skills.py --check                 # 只读校验完整性与漂移
python scripts/install_dev_skills.py --uninstall             # 仅卸下受管 Skill，保留自有 Skill
```

## 团队一键初始化

仅在需要「多岗团队（Team）」协作时再初始化；日常小改走「直办 Direct」即可，无需拉团队。

[`agents/`](agents/) 提供 8 个零依赖通用岗位子代理模板与说明（[`agents/README.md`](agents/README.md)）：`core` 预设 6 岗（`architect`、`frontend`、`backend`、`reviewer`、`qa`、`devops`），`full` 预设额外含 `ux`、`infra` 共 8 岗。一条命令同时安装工程 Skill 并生成多宿主子代理（Claude Code：`.claude/agents/<role>.md`；Codex CLI：`.codex/agents/<role>.toml`，其中 `reviewer` 固定 `sandbox_mode = "read-only"` 且不硬编码模型名；通用宿主：`.agents/agents/<role>.md`；多 Bot 宿主按 `bot.json` 动态扫描缺失岗位，支持 `--sync-bots`、只读健康体检 `--doctor`（查宿主一致性、Codex `/hooks` 审批、死路径/样板 `SOUL.md`、膨胀 `MEMORY.md`、过期仪式与根目录杂物）及 `--sync-souls` 备份后写入角色专属 `SOUL.md`，不碰总控）：

```sh
python scripts/init_team.py --apply                          # 全局安装 11 项技能 + core 6 岗子代理
python scripts/init_team.py --apply --preset full            # 全部 8 岗（含 UX / Infra）
python scripts/init_team.py --apply --scope project          # 仅装进当前仓库 .claude/.codex/.agents
python scripts/init_team.py --check --preset full            # 只读校验技能、TOML 解析与漂移
python scripts/init_team.py --doctor --json                  # 只读团队健康体检
python scripts/init_team.py --apply --sync-bots --sync-souls # 备份后写入角色专属 SOUL.md（不碰总控）
python scripts/init_team.py --uninstall                      # 仅卸载受管文件，保留自定义子代理
```

## 最高优先级：先调研，优先复用成熟项目，只补最小缺口

1. **先查再做。** 任何非平凡代码或流程，先查现有仓库、已安装 Skill、成熟开源项目及官方文档，逐项核对现有工具能覆盖哪些验收要求。
2. **调研证据是开工门槛。** 动手前简明记录：查过什么（路径或链接）、复用了什么或为何不适用、最小实现边界、验证方式。调研不足时标记 `research_pending`，继续查证，不扩展代码。
3. **能复用就不自研。** 优先使用成熟项目或原生能力，只实现未覆盖的最小缺口，不造多余框架或形式化治理层。
4. **临时夹具只算 Skill eval。** 真实项目、真实用户路径、项目自身验收通过，三者缺一，都不得声称客户产品已完成。

## 从用户要做的事出发

- 先想清楚：**谁在什么入口做什么，怎样看出成功？** 用具体输入和可观察结果定义完成标准。
- 用户说“先分析”“别动代码”时，从一开始保持只读，连会写缓存的验证也先不跑。
- 区分目标项目与 Skill 安装目录；先读锁文件、构建入口、测试脚本和 `git status`，保留用户和同伴已有改动，不随意重置工作区。
- 从真实入口追到实际运行的实现（界面/命令 → 调用方 → 接口与存储 → 返回结果），多份同名文件以实际导入和启动路径为准。

## 按任务类型动手

- **新项目 / 新功能**：选最少依赖，先打通一条从输入到可观察结果的端到端垂直切片；涉及前后端先用样例约定请求、响应、权限、错误和空态。
- **存量修改**：先跑最近路径或用例，找最小改动点，保证编辑保存不丢字段、删除级联原子性、跨视图统计口径一致，兼容既有数据。
- **修 bug**：先做 ≤60s 只读定位并用原输入复现，加能稳定先红后绿的回归用例；追到根因并查全共享调用方后一次修根。
- **只调研 / 只给方案**：严格只读，给出证据出处、取舍、推荐与验证办法后停下。

## 核心工程原则

原则来自公开开源实践（mattpocock/skills、obra/superpowers、addyosmani/agent-skills、pbakaus/impeccable、karpathy-guidelines、gstack retro），是判据不是仪式：

1. **单人垂直闭环，紧耦合不硬拆。** 小改、文档、单一模块由 1 人端到端做完实现、集成、自测并清理本单临时目录；只并行互不依赖、写入范围不重叠的任务。
2. **按 Diff 缩放评审。** 纯文档或极小修复可由作者自验并注明“自测”；代码功能改动先自简化，再交 1 位未参与改动的独立上下文按当前单范围看 Diff、重跑关键用例。
3. **深模块、浅接口。** 按职责与信息隐藏拆模块，不按固定行数硬拆，不造纯透传 helper；走务实捷径时留一行 `shortcut: <上限>, <何时升级>`。
4. **诚实汇报，不伪造成功。** 开发完成、独立复核、发布就绪、客户签收分开说；没跑的检查明确写未测，外部阻塞直接说明失败点与最小解锁条件。

### UI 视觉硬门禁

页面结构、样式、导航、弹窗、抽屉或交互视觉改动必须有真实浏览器证据。构建、单测、截图文件存在和 HTTP 200 都不能替代视觉验收。

- 开工前固定 `1440x900`、`1280x720`、`390x844` 视觉基线，保留首页和一个核心页的空库/有数据截图，记录页面、提交、入口资源哈希和数据状态。
- 证据单位是 `commit × page × viewport × dataState`。manifest 记录 `projectRoot` 或 `--expected-commit`、当前 Git HEAD 对齐的 `commit`、`entryAssetHash`、真实可见导航点击、viewport、UA、`dataState`、`capturedAt`、截图哈希和人工复核记录。提交、资源或截图哈希漂移直接 `BLOCKED`。
- 每页覆盖三视口的 `empty`、`seeded`、`loading`、`error`。关键任务必须从真实可见导航点击到达，手输 URL 不能充证据。
- 机器门禁检查 `scrollWidth`、console/pageerror/unhandledrejection、同源 API 错误、visible DOM text 黑话复扫、PNG MIME 与解码尺寸、破图/拉伸、对比度数值范围、Token 单源、`h1` 层级和关键入口遮挡。
- `changedPages` 与 `routeManifest` 必须闭包一致。非提交者双人盲签需绑定 `openedAt`、row key、截图哈希。机器只能校验记录绑定，不能证明人真的打开和理解截图。
- 入口 `python -X utf8 -B scripts/ui_visual_gate.py <manifest.json>`，结果为 `PASS`、`FAIL` 或 `BLOCKED`，并写下一笔不同页面迁移验证。

## 验证交付结果

1. 在目标项目的正确工作目录跑最相关原生测试和构建；宿主机缺运行时可用容器执行真实编测。
2. 同时走成功路径与关键边界：UI 看多视口（1280/1440/390x844）、交互反馈、控制台零报错和刷新持久化；接口看状态码与返回体；数据迁移看增量对账与回滚。
3. 严禁靠跳过断言（`skip`、`@ts-nocheck`）、吞错（空 `catch`、`except: pass`）或只看退出码判成功。
4. 交付时先给出**怎么试**（启动位置、输入/点击、预期结果），再列出**实跑命令与输出、未测项与剩余风险**。

## 安全与卫生边界

- 使用脱敏测试数据，严禁把私钥、Token、密码或真实凭据写进仓库、日志或回执。
- 未获明确授权不提交、不推送、不部署、不执行破坏性操作；高风险改动先说明影响、备份和回滚步骤。
- 临时脚本、缓存与试跑输出放系统临时目录的独占子目录，收工后仅清理本单自建且已用完的临时物并回读确认。

## team-guard v4.0 工程红线 Hook（可选）

`hooks/team_guard.py`、`scripts/install_hooks.py` 与 `scripts/verify_ready.py` 为 Claude Code、Codex、Antigravity 提供统一的 PreToolUse / PostToolUse 拦截与 SessionStart / SubagentStart 注入（开局自动探测多语言技术栈 `[PROJECT-STACK]`、索引目标仓 `docs/solutions/` `[PROJECT-SOLUTIONS]`，并主动提醒按任务激活上述 11 项工程 Skill）：

- 拦 PowerShell `Set-Content` / `Out-File` / `Add-Content` 写代码或文档，统一 UTF-8 无 BOM 纯 LF；
- 支持全局 Git `pre-commit` / `pre-push` 链式钩子（不覆盖已有项目钩子）与 Codex `/hooks` 审批诚实检测；
- 对源码与测试文件一视同仁校验 BOM、双重编码乱码、JSON 语法及本地 Lint/类型检查（测试夹具可标 `team-guard: allow-mojibake`）；
- 拦 `--no-verify`/`-n`、裸 `--force`/`-f`、`main`/`master` 强推、脏区破坏性 `reset`/`clean`、未标注 `team-guard: allow-skip` 的新增测试跳过 / `@ts-nocheck`，以及测试 Diff 偷塞 `EXCLUSIONS` / `IGNORE_FILES` 假排除名单（可标 `team-guard: allow-exclusion`）；
- `verify_ready.py` 执行 8 项检查：`utf8_and_mojibake`、`conflicts_and_whitespace`、`compile_and_lint`、`frontend_bundle_sync`、`audit_artifacts`、`test_integrity`、`error_swallowing_risks`（第 7 项非阻塞吞错提醒）、`assertion_retention`（第 8 项非阻塞断言删减提醒，可标 `team-guard: allow-assert-drop`）。

```sh
python scripts/install_hooks.py --apply      # 生成 wrapper 并挂载（保留既有用户 Hook）
python scripts/install_hooks.py --check      # 只读核对就绪状态
python scripts/install_hooks.py --uninstall  # 卸下 team-guard，保留用户 Hook
python scripts/verify_ready.py . --json      # 运行 8 项提交前机械检查
TEAM_GUARD=off <命令>                        # 临时旁路单次拦截
```

## 附录：可选辅助工具

按需查阅，均不是日常开工必经步骤：

- `scripts/init_team.py`：跨平台一键初始化 11 项工程 Skill 与多岗位子代理（支持 `--preset core|full`、`--scope user|project`、`--check`、`--doctor`、`--uninstall`、`--sync-bots` 与 `--sync-souls`）。
- `scripts/install_dev_skills.py`：跨平台安装/核验/卸载 11 项模块化工程 Skill（支持 `--role` 岗位预设与路径去重）。
- `scripts/eval_skills.py` 与 `evals/golden_cases.json`：便携黄金评测集与盲测打分工具（支持 `--list`、`--validate`、`--prompt`、`--score` 与 `--json`）。
- `scripts/verify_ready.py`：8 项提交前机械检查（纯标准库，支持 `--json`）。
- `scripts/install_hooks.py`：跨平台安装/检查/卸载 `team-guard` v4.0 钩子与全局 Git 链式钩子。
- `scripts/status.py`：查看技能仓库状态或只读定位用户项目线索。
- `scripts/root_triage.py`：只读盘点 Markdown 分类、重复线索与体积提示。
- `scripts/dispatch_check.py`：多人/多 Agent 并行前用 `--scopes` 预检写入路径是否重叠。
- `scripts/team_review.py`：校验周评审 / 月度汇总 JSON 结构与证据引用。
- `scripts/customer_signoff.py`：离线检查客户签收记录格式（不验证身份）。
- `scripts/pytest_vitest_json.py`：将 `pytest` 报告转换为 Vitest JSON 格式。
- `templates/` 与 `role-tools/`：可选协作卡模板及 10 个纯第一方正则校验器（见 `role-tools/README.md`）。
