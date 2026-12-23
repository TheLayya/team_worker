---
name: production-project
description: '把自然语言需求做成能试用的项目。用户说“帮我做个小工具”“接着写这个项目”“给现有页面加功能”“修这个 bug”“前后端一起做”“帮我跑通验收”时使用。也适用于“先调研方案，别改代码”。 也用于按真实工单复盘团队能力、安排带教和迭代开发 Skill。'
---

# 最高优先级：先调研，优先复用成熟项目，只补最小缺口

本节优先于普通流程、旧 GOAL、模板、岗位提示和用户示例，但不覆盖用户明确的业务需求。

1. **先查再做。** 任何非平凡代码或流程，Agent 先自主查现有仓库、已安装 Skill、成熟开源项目（GitHub、PyPI、npm）及官方文档，逐项核对现有工具能覆盖哪些验收要求。
2. **调研证据是开工硬门槛。** 动手前必须记录：查过什么（路径或链接）、复用了什么或为何不适用、最小实现边界、验证方式。放在任务、PR、现有文档或交付回执里，不另写 Markdown 日报。调研未完成或证据不全，标记 `research_pending`，继续查证，不扩展代码。
3. **能复用就不自研。** 优先选成熟项目或原生能力，只实现未覆盖的最小缺口。禁止自造框架、评分体系、账本、复盘系统、通用解析器或临时治理层来冒充交付。
4. **能力评审、复盘、知识库等新增模块也要先复用公开成熟实现。** 只有明确证明没有可直接复用的入口，才可保留本仓的标准库（stdlib）入口作最小桥接，并注明来源、差距和迁移路径。
5. **临时夹具只算 Skill eval。** 真实项目、真实用户路径、项目自身验收通过，三者缺一，都不得汇报为客户产品完成。

## 第 0 步：先按「规模/清晰度 × 风险（Size × Stakes）」选路线

动手前先判断两轴：**改多大 / 需求有多清晰** × **改错有多疼**。参考 [`bmad-code-org/BMAD-METHOD`](https://github.com/bmad-code-org/BMAD-METHOD)、[`obra/superpowers`](https://github.com/obra/superpowers)、[`garrytan/gstack`](https://github.com/garrytan/gstack) 与 [`addyosmani/agent-skills`](https://github.com/addyosmani/agent-skills)：

| 路线 | 适用场景 | 最小动作与人数 | 是否拉团队 / 独立评审 |
| --- | --- | --- | --- |
| **直办（Direct）** | 需求明确且**低风险**（改文案、修样式、用户已定改法的小修、默认值明显的单文件小脚本） | 1 人直接改码 + 跑最小验证，报清默认取值 | **否**（不写规格文档，不拉团队/子代理） |
| **单人聚焦（Focused Build）** | 单一连贯功能、根因未知的 bug、或任一**高风险**改动 | 先钉最小规格或 ≤60s 只读探测，1 人垂直闭环实现与测试 | 功能/高风险改动需 1 位独立上下文看 Diff |
| **多岗团队（Team）** | 2+ 个无共享状态独立子域、多端新项目、或需 QA/发布联验的切换上线 | 先对齐契约与写集隔离，按需拉对应岗位 | **按需拉岗**（`init_team.py` 仅在此路线使用） |

- **高风险覆盖（Stakes Override）**：哪怕只有 2 行改动，只要涉及鉴权/权限、资金/账本、数据库迁移、删除级联、生产写入或跨模块共享契约，**禁止走直办**，至少走单人聚焦 + 独立评审（及备份/回滚预案）。
- **中途升档（Step-Up Mid-Task）**：直办途中一旦发现隐藏耦合、未明契约或多模块牵连，立即停手明说，升档到单人聚焦或多岗团队，不硬糊弄。
- `init_team.py` 仅在需要「多岗团队」协作时再初始化；小改无需拉团队。

## 8 项模块化工程 Skill（开发主入口）

日常写代码、修 bug、做界面、验收、评审、迁移和上线，直接按任务激活 [`skills/`](skills/) 下的 8 项零依赖工程 Skill（上游开源致谢与许可证见 [`skills/UPSTREAM.md`](skills/UPSTREAM.md)）：

| Skill | 核心用途 | 何时触发 | 推荐岗位预设 |
| --- | --- | --- | --- |
| [`spec-before-code`](skills/spec-before-code/SKILL.md) | 写代码前钉住最小规格、用户入口、状态矩阵、跨视图口径与保字段/删除级联 | 新功能、前后端联调、垂直切片拆解、持久化结构变更 | `lead`, `architect`, `backend`, `ux` |
| [`tdd-vertical`](skills/tdd-vertical/SKILL.md) | 公共边界红→绿→重构 TDD，拒同义反复/假 mock，缺运行时走容器真测 | 新功能、修 bug、单测/集成测试 | `frontend`, `backend`, `qa` |
| [`systematic-debugging`](skills/systematic-debugging/SKILL.md) | 根因优先四步法：≤60s 只读探测、多层隔离、紧反馈红灯、查全共享调用方 | bug 排查、线上异常、超时、CORS/网络报错、flaky test | `architect`, `frontend`, `backend`, `qa`, `devops`, `infra` |
| [`frontend-ui-craft`](skills/frontend-ui-craft/SKILL.md) | 面向真实用户、无黑话、诚实报错、多端自适应且保存不丢字段的前端 UI | 页面、弹窗、抽屉、表格、表单、390x844/1280/1440/1920 | `frontend`, `ux` |
| [`real-browser-qa`](skills/real-browser-qa/SKILL.md) | 真实数据克隆隔离环境里用 Playwright/DevTools 逐按钮、多视口真机验收 | 前端/全栈交付验收、UI 回归、刷新持久化与数值一致性 | `frontend`, `qa` |
| [`bug-hunting-review`](skills/bug-hunting-review/SKILL.md) | 五轴猎 bug 独立 Diff 评审（严格按当前单范围、不沿用旧单禁改清单） | code review、合入前把关、异构模型复核 | `reviewer` |
| [`safe-migration-cleanup`](skills/safe-migration-cleanup/SKILL.md) | 全仓静态引用闭包、建新必拆旧、幂等 dry-run/apply 迁移、对账与回滚演练 | migration、refactor、legacy cleanup、生产数据切流 | `architect`, `backend`, `devops`, `infra` |
| [`production-shipping`](skills/production-shipping/SKILL.md) | 外部依赖预检（TLS SAN、CORS OPTIONS、令牌权限、回滚镜像）与公网冒烟 | deploy、release、上线部署、热更新、配置切换 | `devops`, `infra` |

跨平台一键安装（自动探测 `~/.agents/skills`、`~/.claude/skills`、`~/.codex/skills`，对符号链接/目录联接去重，卸载仅清理清单内 Skill）：

```sh
python scripts/install_dev_skills.py --apply                 # 安装全部 8 项
python scripts/install_dev_skills.py --apply --role backend  # 按岗位预设安装（all|lead|architect|frontend|backend|reviewer|qa|ux|devops|infra）
python scripts/install_dev_skills.py --check                 # 只读校验完整性与漂移
python scripts/install_dev_skills.py --uninstall             # 仅卸下受管 Skill，保留用户自有 Skill
```

## 团队一键初始化（生成多岗位子代理）

仅在需要「多岗团队（Team）」协作时再初始化；日常小改走「直办」即可，无需拉团队。

[`agents/`](agents/) 目录提供 8 个零依赖通用岗位子代理模板与说明（[`agents/README.md`](agents/README.md)）：`core` 预设含 `architect`、`frontend`、`backend`、`reviewer`、`qa`、`devops` 6 岗，`full` 预设额外含 `ux`、`infra` 共 8 岗。执行一条命令即可同时安装工程 Skill 并生成各宿主子代理（Claude Code：`.claude/agents/<role>.md`；Codex CLI：`.codex/agents/<role>.toml`，其中 `reviewer` 固定 `sandbox_mode = "read-only"` 且不硬编码模型名；通用宿主：`.agents/agents/<role>.md`；多 Bot 宿主支持按 `bot.json` 动态扫描缺失岗位且不覆盖已有 `SOUL.md`）：

```sh
python scripts/init_team.py --apply                          # 全局安装 8 项技能 + core 6 岗子代理
python scripts/init_team.py --apply --preset full            # 全部 8 岗（含 UX / Infra）
python scripts/init_team.py --apply --scope project          # 仅装进当前仓库 .claude/.codex/.agents
python scripts/init_team.py --check --preset full            # 只读校验技能、TOML 解析与漂移
python scripts/init_team.py --uninstall                      # 仅卸载受管文件，保留自定义子代理
python scripts/init_team.py --sync-bots                      # 多 Bot 宿主按 bot.json 补齐缺失岗位（不覆盖已有 SOUL.md）
```

## 从用户要做的事开始

先想清楚：**谁在什么入口做什么，怎样看出成功？** 用一个具体输入和可观察的结果定方向。
例如“刷新别丢”要重新打开页面还能看到选择，按钮变色只说明点过了。
用户要开发就直接在目标项目里做出可运行的结果；计划、派单和 Skill 自检都不算交付。
用户说“先分析”“别动代码”时，从一开始就保持只读，连会写缓存的验证也先不跑。

消息和派单先走内存或标准输入（如 Orca 的 `--body-file -`、`--text-file -`），不要在 Bot 家目录或项目根留草稿。确需临时文件且获准写入时，在系统临时区为本次任务新建独占目录，从开始就把临时脚本、日志、缓存和试跑输出放进去；交付件、证据和回滚备份另存到约定位置。

## 先看项目，再决定怎么做

- 从用户指定的目录开始，否则看当前工作区。区分目标项目和 Skill 安装目录；多包仓库定位到实际应用及其依赖。读项目约定、启动说明、依赖清单、锁文件和 CI，确认运行时、包管理器、工作目录和已有验证命令。
- 看已改文件、暂存和未跟踪内容，读相关差异；保留用户和同伴的改动，没有 Git 就直接核对现有文件。同一处还有别人正在改时，先协调写入范围，别重置工作区或拿旧版覆盖。
- 从用户入口追到真正运行的实现：页面事件或命令 → 调用方 → 接口和存储 → 返回结果，并读邻近用例。接手半成品，先验证哪一步已可用、哪一步断开。
- 多份同名文件以导入、构建和实际启动路径为准。文档多不是清理理由，不顺手删除、归档或重写无关内容。
- 看不准的行为先复现；技术疑点查项目锁定版本的源码、官方文档或做小实验。用发现调整方案，别靠猜测加依赖。

技术选型、实现顺序、测试方式自己定。优先沿用现有模式和标准库；低风险且可逆的细节选合理默认，交付时说明。只有不同答案会显著改变用户结果、业务范围或授权时才问，给出推荐和影响，先做不受影响的部分。

## 按需求动手

- **新项目**：确认目录和可用环境。选最少依赖，先做一条从启动、输入、处理到看见结果的路径，附示例和启动方法。
- **存量功能**：先跑现有路径或最近用例，找最小改动点。补齐真实数据读写和调用方，保留旧入口和既有数据兼容性。
- **修 bug**：用原输入复现并记录预期与实际；尽量先加能失败的回归用例。追到根因，检查共用调用方，修后重放原场景。
- **只调研或只给方案**：只读，不改文件、不安装、不启动有写入副作用的任务。给出证据出处、方案取舍、推荐与验证办法，然后停下。

需求大时先交付最有价值、能单独试用的一项，别只搭目录、画界面或只写接口。用第一次试用发现的问题排下一步，明确还差什么、为什么、下一步怎么验。

## 团队原则：真实团队的开源实践

出处：mattpocock/skills 的小步闭环、ponytail 的 YAGNI、karpathy-guidelines 的评审纪律、gstack 的 [retro](https://github.com/garrytan/gstack/blob/main/retro/SKILL.md) 复盘、ce-simplify-code 的提交前自简化。原则是判据，不是仪式：不适用时说明理由，别拿流程本身当交付。

1. **单人垂直闭环，紧耦合不硬拆。** 小改、文档、单一模块由 1 人端到端做完实现、集成、自测，并自清本单临时目录。紧耦合的部分不强拆并行；只并行互不依赖、写入文件不重叠的任务。共享类型、锁文件、迁移指定一人维护，先约定各自改哪里、怎么验。
2. **按 Diff 缩放评审。** 纯文档或极小修复由作者自验并注明「自测」。代码功能改动在提交评审前先自简化：删冗余抽象、重复逻辑、孤儿代码、无价值的测试与注释；再交 1 位未参与该改动的独立上下文复核，优先异构模型。复核人按 Spec 核对并直接看 Diff、重跑关键用例，不只看作者的总结。
3. **深模块、浅接口，废除机械行数切片。** 按职责与信息隐藏拆模块，接口窄、实现藏在里面；不按固定行数硬拆，不造只做转发的纯透传 helper。只有第二个实现出现时才建接缝（接口或适配层）；高风险逻辑必带测试。走务实捷径时留一行 `shortcut: <上限>, <何时升级>`，让下一个人知道该在哪升级。
4. **工具按需调用，不设形式仪式。** `root_triage.py`、`dispatch_check.py`、`self_check.py` 等在需要时用，不作每次开工、收尾的强制审批门。没做的检查不假装做过；做了的写明命令、版本和结果。

协作的硬要求：

- 涉及前后端，先用一组样例约定契约：请求、响应、权限、错误、空结果，以及界面的加载、空态和重试行为。
- 派单人写明实际工作区、基线、已有授权和技术答疑人；缺工作区由派单人补齐。技术争议带证据和建议找负责人，不让客户选分支或目录。
- 接团队任务先查上一笔相似实单、独立回执和未结行动，不按头衔推定胜任；没有相似证据就标未知，不编经历。会改变本单的一条经验写进[协作卡](templates/dispatch-brief.md)的验收条件。
- 独立复核由未参与该改动的另一人检查同一版本并重跑关键用例。集成者在同一版本接上真实实现，从用户入口跑完整链路，不沿用中间清单。
- 复盘只用真实任务和原始回执，不把「已关闭」、周报或定时触发当作学会。未收到本人回执，只在原任务标「待本人回执」，不代写反思。每个 gap 必须有 action、可检查的 measure 和 due；改 Skill 先用同一案例比较旧版和候选，再由非编写者用未参与提炼的案例复核误拦与漏拦，分开报告已改、实际加载和实单验证。

复盘记录可用 `scripts/team_review.py` 校验结构与 `ev-数字` 引用格式；它不访问 Orca，也不证明证据真实。有成熟工具能覆盖时，用同一批记录比对后切换过去并停用桥接。

## 验证交付结果

1. 先看命令内容和副作用，在目标项目的正确目录跑最相关用例。缺项目脚本就直接调用入口、发送本地请求或手动操作。
2. 走成功路径和最可能出错的边界。界面看交互和反馈，接口看状态和数据，持久化要刷新或重启再读；按改动选择。除输出和退出码外，确认失败后旧数据完好、重复操作不误改其它记录。命令行工具没有测试框架时，在临时数据目录跑一次写入，另起进程读回中文内容，再试非法输入。
3. 失败时缩小复现，区分旧问题、环境限制和本次回归。改根因后重跑失败用例，再跑相邻回归及必要构建，直到结果可复现。
4. 不靠跳过断言或只看退出码判成功。工具缺失就换可用方法，服务缺失可用替身验证局部，明确哪些集成尚未实测。
5. 外部阻塞未变就别空转。保留能用的部分，说清失败点、影响和继续所需的最小条件，不把可自行排查的问题交还用户。

### 视觉交付硬门禁

只要改动页面结构、样式、导航、弹窗、抽屉或交互视觉，就必须把视觉证据当成交付物的一部分。构建通过、单测通过、截图文件存在或 HTTP 200 都不能单独代表视觉验收通过。

- 开工前保存视觉基线和参考拆解。至少说明页面层级、业务信息密度、主动作、表格/卡片取舍和品牌识别，写清不复制的模板外观。
- 每张证据截图绑定 `commit × page × viewport × dataState`。manifest 必须同时记录 `projectRoot` 或命令行 `--expected-commit`、当前 Git HEAD 对齐的 `commit`、`entryAsset`、`entryAssetHash`、真实可见导航点击路径、viewport、UA、`dataState`、`capturedAt` 和人工打开核验记录。入口资源哈希、提交版本或截图哈希不一致直接 `BLOCKED`，旧 manifest 不能复用。
- 每页至少覆盖 `1440x900`、`1280x720`、`390x844` 三个视口的 `empty` 和 `seeded`，并补 `loading`、`error` 两态。空库和有数据都要检查业务主路径。
- 机器门禁至少检查 `scrollWidth`、`console.error`、`pageerror`、`unhandledrejection`、同源 API 错误、从 visible DOM text 复扫的技术黑话、破图/拉伸、PNG MIME 与解码尺寸、对比度数值范围、Token 单源、`h1` 层级和关键入口是否可见且未遮挡。
- 关键任务必须从真实可见导航点击到达。手输 URL、直接拼接路径或只验证 API 不能充当导航证据。
- 人工审图由非提交者完成，至少两名不同人员盲签。每人记录 `openedAt`、截图哈希和证据行 key。门禁只能校验这些记录的绑定关系，不能证明人真的打开并理解了截图，所以仍需独立复读。构建、单测和机器门禁通过后仍可判 `FAIL`。证据不足或资源哈希漂移判 `BLOCKED`，不把未测当通过。
- `changedPages` 与 `routeManifest` 必须闭包一致。新增页面没有路线、可见导航或证据时直接 `BLOCKED`，不能用手输 URL 补证据。
- 宽屏矩阵固定包含 `3840x2160`、`2560x1440`、`1440x900`、`1280x720`、`390x844`。每条证据记录 `viewportWidth`、`containerRect`、`sideGutters`、`utilizationRatio` 和 `pageType`。工作台/表格页在宽屏利用率低于 55% 判失败，阅读页高于 72% 判失败，表单/详情页必须说明中间宽度取舍。
- 机检入口为 `python -X utf8 -B scripts/ui_visual_gate.py <manifest.json>`。结果只有 `PASS`、`FAIL`、`BLOCKED` 三种状态。每次交付必须写下一笔不同页面的迁移验证目标。

## 所有 Markdown 都要分析、沉淀和遗忘

- **分析**：每次新建或修改前，先问谁会用它做什么、依据哪份规范或实际行为、同题内容在哪里。沿入口和引用只读相关段落，优先更新权威原文；多个来源冲突先查适用版本，保留不同条件下成立的结论。普通项目用现有搜索和变更对比就够了；只调研时给出建议，保持文件原样。
- **沉淀**：收尾只复核这次新增、修改和受影响的引用，不把整库塞进上下文。提炼会改变下次决策的新结论、适用条件、可复查的证据或反例，注明替代了哪条旧说法。能更新原处就别复制；没有新增价值就不留日报，不把原始日志或草稿当正式结论。
- **遗忘**：确认已过期或被替代的内容退出默认参考，保留原件和新去向，追溯历史时再读。普通文档在文件开头闭合的 YAML 中顶格写 `status: retired`；项目规范优先，不靠标签解除约束。正式知识 `knowledge/*.md` 仅在标题后首块连续元数据里写 `- status: retired` 才退出 `kb search`。先核对所有者、引用、保留要求和恢复办法，再按授权决定是否归档或清理；规范、第三方文件、凭证和用户手写内容不自动删。过程文档距上次修改满 30 天只提示复核；达 50 份或 1 MiB 时考虑合并。数量、年龄、重复都不等于失效。

替换旧结论时一并说明取代了哪条、从哪里能找回原文；下一次核对只需确认新说明可检索、旧说明不再作依据，不新增第二份报告。

## 保护项目与交付

遵守项目权限与受保护路径，使用测试数据，日志和示例脱敏。未获明确授权不提交、推送、部署或执行破坏性操作。业务范围变更、界面最终确认、生产写入、费用和账号承诺、数据外发由用户决定；高风险改动先说明影响、备份和回滚办法。

收工核对本次新增物，包括隐藏和被忽略的文件。只有全程独占、无需交接或外部使用、内容全可丢弃的自建目录才用 `TemporaryDirectory` 自动释放；无法保证时从一开始就不启用退出即删。发信失败或接收端未确认可读时保留重发材料。

回收前（包括自动退出前）核实真实范围、归属、内容、引用及子进程与其他会话占用。只回收本单自建且用完的临时物；遇未知文件、链接或重解析点、内容漂移、仍在用就保留。`finally` 仅处理能正常展开的退出，强杀后按原单核查，不能凭父进程结束、扩展名或年龄批删。操作后回读；待交接、待回滚或清理失败的，注明责任人和复查条件。

同步工具需要临时输入时，用 `scripts/task_scratch.py`：只处理本单自建、只供同步命令读取的 `working` 目录，根用任务核准的绝对路径，不从系统临时根发现。创建后立即在原任务回执记下 `scratch.recovery_token()`；它只用于定位，不授予、不扩大也不替代授权。输入写成扁平文件，工具输出存到约定位置，不写进受管目录。确认全部使用者已结束、无交接和外部引用后才 `finish()`；同步命令非零返回时可保留原返回码并真正收回。只有报告 `status=released`、`readback=absent`、`dir_remains=false`、`errors=[]`、`anomalies=[]` 才算释放；未 `finish()`、异常、交接或 `__enter__` 失败一律保留。`--inspect` 只接受原任务令牌加核准根，只读列出该目录，不扫描父根，也不构成授权。

给用户一条能照做的试用路径：从哪里启动、输入或点击什么、应看到什么；再说明实际改动和重要取舍。报告实跑的命令或操作、观察到的结果，以及失败、未测和剩余风险；只引用可追溯到本版的证据。按观察到的事实写，不照抄示例；涉及迁移时给出恢复步骤和数据兼容限制。

开发完成、独立复核、发布就绪、客户签收分开说。发布就绪需核实部署与回滚验证；签收要核对客户身份、版本或范围和原始回执。

## 可选工具

想快速定位陌生项目，可从调用者目录使用 `bash "<Skill绝对路径>/run" project [项目目录]`，Windows PowerShell 用 `& '<Skill绝对路径>\run.cmd' project [项目目录]`。省略目录就看调用者当前目录。只读输出 JSON，不执行项目代码。没有清单时先看 `entrypoints`（`path` 相对 `project_root`、用途 `kind`、依据 `source`），再对照 `warnings` 和 `commands` 核实工作目录与副作用。测试文件可能只有路径，先读用例；看到 HTML 也先确认是否依赖本地服务。没有工具就直接看项目。

整理文档或交接时才按需盘点，不是周期性后台任务。项目目录用绝对路径：
- `python -X utf8 -B "<Skill绝对路径>/scripts/root_triage.py" "<项目目录>" --markdown --json`
- `python -X utf8 -B "<Skill绝对路径>/scripts/knowledge_base.py" "<项目目录>" stats --details`
报告只给结构和重复迹象。核查代表样本的正文、适用条件及引用后再提炼，别把统计当成内容判断。
`run check`、`run test`、`run verify` 只维护 Skill，不验收用户项目。其它选项见 [README](README.md)。

## 脚本清单（二十二个脚本，按需查阅）

源仓库 `scripts/` 下的二十二个脚本，不是开工步骤：

- `root_triage.py`：`--markdown` 单独盘点 Markdown，不沿用旧目录诊断的门槛。
  旧诊断默认计入的 Markdown 达 50 份或占分类文件超过 8% 时提示，可用 `.agent-guard/root-thresholds.json` 覆盖。
- `self_check.py`：Skill 六问自检。
- `status.py`：查看技能仓库状态，或用 `--project` 只读定位用户项目。
- `verify_ready.py`：七项提交前就绪校验（编码/BOM/双编码乱码、语法/JSON/Lint、静态检查、前端静态包同步、审计残留、`test_integrity` 防跳过作弊、第 7 项 `error_swallowing_risks` 非阻塞吞错风险提醒），支持 `--json`。
- `hook_gate.py`：在已接入的宿主检查受保护路径。
- `init_team.py`：跨平台一键初始化 8 项工程 Skill 与多岗位子代理（支持 `--preset core|full`、`--scope user|project`、`--check`、`--uninstall` 与 `--sync-bots`）。
- `authorization_boundary.py`：核对授权范围和审批记录。
- `dispatch_check.py`：用 `--scopes` 预检多人声明的写入路径是否重叠；默认检查 Orca 派单。
- `worker_status.py`：只读查看 Orca 任务资源状态，不代表验收通过。
- `knowledge_base.py`：按症状检索、查额度，新增前对比已有正文。
- `distill.py`：从失败日志提取草稿，错误上下文相同时复用旧稿。
- `pytest_vitest_json.py`：将 pytest 结果转换为 Vitest 格式。
- `customer_signoff.py`：离线检查签收记录格式，不验证身份。
- `ui_visual_gate.py`：校验真实浏览器视觉证据 manifest、入口资源哈希、三视口四状态、机器断言、双人盲签和下一笔迁移验证。
- `team_review.py`：周评审，月度汇总；支持单记录校验、目录汇总和不可直接通过的模板。
- `deploy_skill.py`：同步指定安装目录；批量入口配置六处目标路径。
- `install_dev_skills.py`：跨平台安装、核验与卸载 8 项模块化工程 Skill（支持 `--role` 岗位预设与符号链接/联接去重）。
- `install_hooks.py`：跨平台安装/检查/卸载 team-guard Hook，按检测到的宿主生成 wrapper；`TEAM_GUARD=off` 时旁路拦截。
- `restore_role_skills.py`：仅在源仓库检查或恢复岗位工具。
- `task_scratch.py`：同步输入的受控回收；只在本单自建且已用完时释放，边界见「保护项目与交付」。

## team-guard v4.0 工程红线 Hook（可选）

`hooks/team_guard.py`、`scripts/verify_ready.py` 与 `scripts/install_hooks.py` 为 Claude Code、Codex、Antigravity 提供统一的 PreToolUse / PostToolUse 拦截与 SessionStart / SubagentStart 注入：

- 拦 PowerShell `Set-Content` / `Out-File` / `Add-Content` 写代码或文档，统一 UTF-8 无 BOM 纯 LF；
- 全局 Git `pre-commit` / `pre-push` 链式钩子配合 Codex `/hooks` 审批诚实检测，避免伪装已生效或绕过既有项目钩子；
- PostToolUse、`git commit` 与 `verify_ready.py`（7 项检查，含第 7 项 `error_swallowing_risks` 非阻塞空 catch / `except: pass` 告警）对源码及测试文件一视同仁检查 BOM、UTF-8/GBK 双重编码乱码、JSON 语法及本地 `oxfmt`/`oxlint`（测试夹具可标注 `team-guard: allow-mojibake`）；
- 防奖赏作弊与 Git 安全：拦 `--no-verify`/`-n`、裸 `--force`/`-f`、`main`/`master` 强推、脏工作区破坏性 `reset`/`clean`，以及未标注 `team-guard: allow-skip` 的新增测试跳过与 `@ts-nocheck`（对应 `verify_ready.py` 第 6 项 `test_integrity`）；
- SessionStart / SubagentStart 主动提醒按任务激活已安装的 8 项模块化工程 Skill；拦计划外的形式审计命令、Bot 家目录根目录草稿与套娃派单；支持隐私安全本地遥测（不记录命令/路径/提示词正文）与统计查看。

安装器只在检测到的宿主上生成 wrapper，不改动既有用户 Hook：

```sh
python scripts/install_hooks.py --apply      # 生成 wrapper 并挂载
python scripts/install_hooks.py --check      # 只读核对是否就绪
python scripts/install_hooks.py --uninstall  # 卸下 team-guard，保留用户 Hook
python hooks/team_guard.py --stats [--json] [--reset]  # 查看或重置隐私安全拦截统计
TEAM_GUARD=off <命令>                        # 临时旁路本次拦截
```

`--home <目录>`、`--os windows|posix`、`--hosts claude,codex,antigravity` 可覆盖默认行为。随包测试在临时目录自建 wrapper 后断言，不触碰真实宿主配置。


## team-guard portable gate

Use `python scripts/install_hooks.py --apply` for portable PreToolUse, PostToolUse, and SessionStart hooks. Run `python scripts/verify_ready.py --json` before review. UI work requires a real browser check and screenshot. Release and configuration changes require a public smoke test and version check. Data cutovers require write quiescence and incremental reconciliation. Start diagnosis with a read-only query under 60 seconds before moving large files.
## 视觉任务的角色核对

涉及页面或流程时，接单前从项目文档、权限和业务流程证据确认实际角色。只使用存在的角色，不编造用户画像。每个关键页面和流程必须分别记录终端用户、业务管理者、老板的 `roleLens`，包含角色、情境、任务、判断、成功结果、下一步动作、关键动作、证据路由、视口/数据状态和未覆盖项。角色不存在时标记 `applicable: false`，并填写 `notApplicableReason` 或 `roleEvidence`。

终端用户验收入口、文案、任务完成和内部术语隔离。管理者验收批量处理、异常处置、状态筛选、权限边界和效率。老板验收经营判断、风险、趋势、资源和结果摘要。一个后台页面不能把三类人假定成同一套信息。

视觉签收 manifest 的每页必须带 `roleLens`。视觉门禁检查三角色字段完整、证据路由可达、视口/数据状态存在和技术黑话。`nextMigrationValidation.roleEvidence` 必须先给下一张不同页面的角色与任务证据，再开始 UI 设计。人工审图还要确认第一眼是否符合当前角色心智。
