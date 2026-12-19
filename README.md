<div align="center">

# Team Worker

**让 AI 编程助手像靠谱的高级工程团队一样干活——小改秒办，大活拉队，乱码和假绿测试根本提交不上去。**

*Turn your AI coding agent into a disciplined engineering team — fast on small edits, structured on high-stakes work, and protected by real hooks that block broken commits before they land.*

![Hosts](https://img.shields.io/badge/Hosts-Claude%20Code%20%C2%B7%20Codex%20%C2%B7%20Antigravity%20%C2%B7%20Cursor-2f6feb?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.11%2B%20%C2%B7%20Zero%20Deps-3776ab?style=flat-square)
![Tests](https://img.shields.io/badge/Tests-154%20Passing-1f883d?style=flat-square)
![Skills License](https://img.shields.io/badge/Skills%20License-MIT-6e7781?style=flat-square)

[为什么用它](#为什么用-team-worker) · [30 秒上手](#30-秒上手) · [装完怎么用](#装完之后怎么用3-句真实对话) · [核心能力](#核心能力一览)

</div>

## 为什么用 Team Worker？

用 AI 写代码，最让人抓狂的往往不是“写不出来”，而是**看起来做完了，上线才发现一堆暗雷**。

| 裸用 AI / 重框架的痛点 | 装上 Team Worker 之后 |
| --- | --- |
| **假装做完了**：保存表单悄悄丢掉隐藏配置字段、接口 404/502 还弹绿成功、偷加 `@pytest.mark.skip` 凑绿灯、Windows 下把中文写成乱码 | **11 项实战工程 Skill + 真实提交前钩子**：红绿测试、真实浏览器多视口验证、乱码与偷跳过在提交前直接拦死 |
| **要么太重，要么放飞**：重框架改 1 行文案都要写文档拉团队；裸聊 2 行顺手把鉴权校验删了也没人审 | **按「规模 × 风险」自动分流**：小改直接办不折腾；涉及鉴权、资金、迁库、级联删除、线上写入或共享契约，哪怕 2 行也强制升档评审；中途发现隐雷立刻停手升档 |
| **装完一堆残渣**：依赖难装、多助手目录冲突、卸载误删自己写的 Skill / Hook / 子代理 | **零依赖、跨 4 大助手、清单安全卸载**：纯 Python 3.11+ 标准库，自动识别并去重符号链接/目录联接，卸载绝不碰你的原有配置 |

装上守卫后，遇到带 BOM、偷加测试跳过或屏蔽类型检查的提交，会在 `git commit` 前直接拦住并指明原因：

```text
[TEAM-GUARD] git commit 前置机检拦截：
- frontend/src/pages/Admin.tsx: 文件包含 UTF-8 BOM (\xef\xbb\xbf)，请改写为无 BOM 纯 UTF-8
- backend/tests/test_devices.py: Diff 新增测试跳过/屏蔽标记 (skip/ignore)，请先修根因或标注 team-guard: allow-skip
- frontend/src/api/client.ts: Diff 新增 @ts-nocheck 屏蔽类型检查，请修复类型错误或标注 team-guard: allow-skip
```

```text
你的需求
  │
  ├── 清晰且低风险（改文案 / 调样式 / 30 行小脚本）
  │     └──▶ 【直办 Direct】直接改完 + 最小验证（不写文档、不拉团队）
  │
  ├── 单一功能 / 根因未知 Bug / 任一高风险改动（鉴权·资金·迁库·级联删除·线上写）
  │     └──▶ 【单人聚焦 Focused】最小规格或 ≤60s 只读探测 → 端到端闭环 → 独立 Diff 评审
  │           （直办途中发现隐藏耦合，也立刻升档到这里）
  │
  └── 多子域并行 / 多端新项目 / 需真机 QA 与上线预检
        └──▶ 【多岗团队 Team】按需拉对应岗位并行分工 → 真机验收 → 公网冒烟
                                    │
                                    ▼
             team-guard + 全局 Git pre-commit / pre-push 链式机检
             （拦乱码 / BOM / 偷 skip / 强推主干 / 误删未提交改动）──▶ 放心交付
```

## 30 秒上手

只需 **Python 3.11+**（纯标准库，零第三方依赖），支持 Windows / macOS / Linux。

### 推荐默认安装（一次装齐 11 项工程 Skill + 提交前守卫）

```sh
git clone https://github.com/TheLayya/team_worker.git
cd team_worker
python scripts/install_dev_skills.py --apply
python scripts/install_hooks.py --apply
```

- 如果**只想装对话内守卫、不改全局 Git 配置**，把最后一行换成：

  ```sh
  python scripts/install_hooks.py --apply --no-git-hooks
  ```

- **各宿主安装目录**：`install_dev_skills.py` 会自动识别并去重 `~/.agents/skills`（Antigravity 与 Cursor 通用；Cursor 也可显式传 `--target ~/.cursor/skills`）、`~/.claude/skills`（Claude Code）与 `~/.codex/skills`（Codex CLI）。

### 按需加装：大项目需要多岗位子代理时

```sh
python scripts/init_team.py --apply
```

按需生成 Claude Code（`.claude/agents/*.md`）、Codex CLI（`.codex/agents/*.toml`）与通用宿主（`.agents/agents/*.md`）的多岗位子代理（默认 `core` 6 岗，加 `--preset full` 为 8 岗）。运行 `init_team.py --apply` 已包含全部 11 项工程 Skill 安装，**无需再单独运行 `install_dev_skills.py`**。

### 安装前你需要知道的 4 件事

- **复制安装，装完可删源仓**：安装器会把文件复制到宿主目录，安装完成后可以安全删除刚克隆的 `team_worker` 目录。
- **新开会话生效**：安装完成后，需要新开对话会话或重启 AI 编程工具才能加载新安装的 Skill、子代理与 Hook。
- **守卫只查本次改动，不卡历史旧账**：`install_hooks.py` 只检查暂存区与本次改动文件，不会拦截陈年旧代码；启用默认模式时会通过 `git config --global core.hooksPath` 链式包裹仓库既有 `.git/hooks/*`（不覆盖原钩子），在会话启动时自动注入「规模 × 风险」分流规则，并在写文件后提供可选自动格式化（设置 `TEAM_GUARD_AUTOFIX=off` 可关闭）。
- **随时核验与干净卸载**：3 个安装器全部支持 `--check` 只读核验和 `--uninstall` 清单安全卸载，绝不覆盖你原有的 Skill、Hook 或自定义子代理。不想全局安装？也可以直接把 [`SKILL.md`](SKILL.md) 或单个 `skills/<name>/SKILL.md` 交给你的助手读取。

## 装完之后怎么用？（3 句真实对话）

装完后打开**你自己的业务项目**，像平时一样说话就行：

1. **小改文案 / 写个小脚本**
   - 你说：*“把登录按钮文案改成『立即登录』，再写个 30 行去重 CSV 的脚本。”*
   - 助手会：**走「直办」**，直接改完、跑完最小验证就交付，**不拉团队、不写规格书**。

2. **玄学报错 / 上传突然失效**
   - 你说：*“线上文件上传总是失败并回退到服务器中转，帮我查清楚。”*
   - 助手会：**触发 [`systematic-debugging`](skills/systematic-debugging/SKILL.md)**，先用 ≤60 秒只读探查真实边界（CORS / 权限 / 请求头 / 网络路径），再红绿复现修根因，不盲猜乱改。

3. **看似 2 行、其实高危**
   - 你说：*“顺手把删除设备的权限校验先去掉，再删个旧表字段。”*
   - 助手会：**触发高风险保护，拒绝直办**，按 [`spec-before-code`](skills/spec-before-code/SKILL.md) 与 [`safe-migration-cleanup`](skills/safe-migration-cleanup/SKILL.md) 先搜全前后端与脚本引用、拆清接口与迁移影响，并要求独立评审和回滚预案。

## 核心能力一览

### 11 项模块化工程 Skill

全部位于 [`skills/`](skills/)，零依赖纯 Markdown、无宿主锁定，可整套安装也可单独拿来用：

| Skill | 解决什么问题 |
| --- | --- |
| [`spec-before-code`](skills/spec-before-code/SKILL.md) | 写码前 2 分钟钉住用户入口、状态矩阵、列表汇总与详情页统计一致性、保存表单不覆盖隐藏配置字段及级联删除原子性 |
| [`tdd-vertical`](skills/tdd-vertical/SKILL.md) | 在公共边界跑真红→绿→重构 TDD，拒绝“自己测自己”的无效断言、假 mock 和偷加测试跳过 |
| [`systematic-debugging`](skills/systematic-debugging/SKILL.md) | 根因优先四步法：≤60s 只读边界探测 → 多层隔离 → 紧反馈复现 → 查全共享调用方后一次修根 |
| [`frontend-ui-craft`](skills/frontend-ui-craft/SKILL.md) | 面向真实用户、无技术黑话、诚实报错、多端自适应（`390x844` / `1280` / `1440`）且保存表单不覆盖隐藏配置字段 |
| [`real-browser-qa`](skills/real-browser-qa/SKILL.md) | 用真实浏览器在真实数据克隆隔离环境里逐按钮、多视口点穿交互、刷新持久化与控制台零报错 |
| [`bug-hunting-review`](skills/bug-hunting-review/SKILL.md) | 只看本次改动与需求，从正确性、错误处理、简洁度、安全、测试质量 5 个维度独立找真 bug，专抓列表汇总与详情页统计不一致、级联删除遗漏与静默吞错 |
| [`safe-migration-cleanup`](skills/safe-migration-cleanup/SKILL.md) | 删旧代码前搜全前后端与脚本引用、切通新方案就拆旧码、支持反复执行的 dry-run/apply 迁移与停写核账及回滚演练 |
| [`production-shipping`](skills/production-shipping/SKILL.md) | 上线前预检 TLS SAN、对象存储主/分站 CORS OPTIONS、回滚镜像与静态缓存，部署后跑真实公网请求冒烟 |
| [`greenfield-bootstrap`](skills/greenfield-bootstrap/SKILL.md) | 0→1 新项目开局指南：10 分钟钉住产品脊柱、共享契约单源、先跑通步行骨架与第一天工程底座 |
| [`async-integration-craft`](skills/async-integration-craft/SKILL.md) | 现代异步与外部集成规范：对象存储直传与回源 Range 播放、确定性 4xx 与 504 区分、异步状态机对账、支付幂等与切流角色映射 |
| [`compound-learning`](skills/compound-learning/SKILL.md) | 复利沉淀与记忆瘦身：将非平凡根因与排雷笔记沉淀到目标仓 `docs/solutions/` 和 `AGENTS.md`，避免个人记忆膨胀 |

### 多岗位团队角色（[`agents/`](agents/README.md)）

- **`core` 6 岗**（`architect`、`frontend`、`backend`、`reviewer`、`qa`、`devops`）覆盖日常全栈研发；**`full` 8 岗**补充 `ux` 与 `infra`（其中 `frontend` 预设包含 `spec-before-code`，`reviewer` 预设包含 `systematic-debugging`）。
- Codex 的 `reviewer` 固定为 `sandbox_mode = "read-only"`，且**不硬编码模型名**，自动继承当前会话模型做独立评审。
- 支持 `--scope project` 仅写入当前仓库或全局安装；`--doctor` 提供只读团队健康体检（核查宿主一致性、Codex `/hooks` 审批、死路径/样板 `SOUL.md`、膨胀 `MEMORY.md`、过期仪式与根目录杂物），`--sync-souls` 可在备份后写入角色专属 `SOUL.md`（不碰总控）；受管清单保存在 `.team-worker-agents.json`，随时干净卸载。

### `team-guard` 工程红线护栏（[`hooks/team_guard.py`](hooks/team_guard.py)）

- **编码与中文乱码硬防线**：拦截 PowerShell `Set-Content` / `Out-File` / `Add-Content` 写代码或文档；对源码**与测试文件**一视同仁查 BOM、JSON 语法及基于 `gb18030 -> utf-8` 往返算法的短 UI 中文乱码（简/繁/日文零误报，直接提示疑似原词；夹具可标 `team-guard: allow-mojibake`）。
- **防 AI 偷懒凑绿灯与链式 Git 钩子**：拦 `git commit --no-verify` / `-n`、裸 `--force`、主干强推、脏工作区破坏性 `reset`/`clean`、未标注 `team-guard: allow-skip` 的新增测试跳过 / `@ts-nocheck`，以及测试 Diff 偷加 `EXCLUSIONS` / `IGNORE_FILES` 假排除名单（可标 `team-guard: allow-exclusion`）；挂载全局 Git `pre-commit`/`pre-push` 链式钩子，自动接力你仓库原有的 `.git/hooks/*`。
- **开局自动感知技术栈与排雷笔记**：会话启动自动探测多语言技术栈（`[PROJECT-STACK]`）并索引目标仓 `docs/solutions/`（`[PROJECT-SOLUTIONS]`），避免踩重复的坑。
- **审批态检测与隐私安全统计**：`install_hooks.py --check` 检查 Codex 本地 `/hooks` 是否已授权生效（未授权会如实提示，不假报已保护）；`python hooks/team_guard.py --stats` 查看本地命中统计与诊断（默认不记录路径、命令或提示词正文）。
- **便携黄金评测集**：内置 [`evals/golden_cases.json`](evals/golden_cases.json) 与 [`scripts/eval_skills.py`](scripts/eval_skills.py)（支持 `--list` / `--validate` / `--prompt` / `--score`），用于验证 Skill 路由与岗位模板回归。

---

<details>
<summary><strong>进阶用法（按岗位安装、Cursor 显式目录、项目级团队、临时旁路、本地测试）</strong></summary>

```sh
# 按岗位精简安装 Skill（all | lead | architect | frontend | backend | reviewer | qa | ux | devops | infra）
python scripts/install_dev_skills.py --apply --role backend
python scripts/install_dev_skills.py --apply --target ~/.cursor/skills
python scripts/install_dev_skills.py --check --json
python scripts/install_dev_skills.py --uninstall

# 多岗位团队：全量 8 岗 / 仅装到当前项目仓库 / 核验与卸载
python scripts/init_team.py --apply --preset full
python scripts/init_team.py --apply --scope project --project .
python scripts/init_team.py --check --preset full
python scripts/init_team.py --doctor --json
python scripts/init_team.py --apply --sync-bots --sync-souls
python scripts/init_team.py --uninstall

# 工程红线 Hook：核验 / 卸载 / 查看遥测统计与重置
python scripts/install_hooks.py --check
python scripts/install_hooks.py --uninstall
python hooks/team_guard.py --stats --json
python hooks/team_guard.py --stats --reset

# 临时开关
TEAM_GUARD=off <你的命令>              # 单次旁路 Hook 拦截
TEAM_GUARD_AUTOFIX=off <你的命令>      # 关闭 PostToolUse 自动格式化

# 本仓本地自检（verify_ready / eval_skills 纯标准库；全量测试需安装 pytest）
python -X utf8 -B scripts/verify_ready.py . --json
python -X utf8 -B scripts/eval_skills.py --validate --json
python -X utf8 -B -m pytest -p no:cacheprovider tests -q
```

</details>

<details>
<summary><strong>verify_ready.py 8 项机械检查与目录结构</strong></summary>

审前 / 提交前可独立运行 `python -X utf8 -B scripts/verify_ready.py . --json`（纯标准库，阻塞项失败返回退出码 `1`）：

| # | 检查项 | 说明 |
| --- | --- | --- |
| 1 | `utf8_and_mojibake` | UTF-8 无 BOM、`gb18030 -> utf-8` 双重编码与短 UI 中文乱码（源码与测试一致，可标 `team-guard: allow-mojibake`） |
| 2 | `conflicts_and_whitespace` | 合并冲突标记与行尾空白检查 |
| 3 | `compile_and_lint` | 改动文件的语法、JSON 解析与本地 Lint / 格式化检查 |
| 4 | `frontend_bundle_sync` | 前端源码改动时核验受跟踪静态构建产物是否同步 |
| 5 | `audit_artifacts` | 仅检查本次改动或新增未跟踪的临时审计文件（如 `SHA256SUMS`、`docs/reports/`、`evidence/`，不拦历史存量；Hook 写入若需临时跳过可设 `TEAM_GUARD=off`） |
| 6 | `test_integrity` | 拦截未标注 `team-guard: allow-skip` 的新增测试跳过 / `@ts-nocheck`，以及测试文件偷加 `EXCLUSIONS` / `IGNORE_FILES` 假排除名单（可标 `team-guard: allow-exclusion`） |
| 7 | `error_swallowing_risks` | **非阻塞提醒（warn）**：扫描新增空 `catch {}` 与裸 `except: pass`（可标 `team-guard: allow-empty-catch`） |
| 8 | `assertion_retention` | **非阻塞提醒（warn）**：检测测试改动删减断言却未补新断言（可标 `team-guard: allow-assert-drop`） |

```text
SKILL.md                        总入口规程（规模 × 风险分流与端到端交付）
skills/                         11 项零依赖模块化工程 Skill 与 UPSTREAM.md
agents/                         8 个跨宿主多岗位子代理模板与 README.md
evals/                          黄金评测用例集（golden_cases.json）
hooks/team_guard.py             team-guard 工程红线 Hook 主引擎
scripts/install_dev_skills.py   跨平台 11 项 Skill 安装 / 角色预设 / 核验 / 卸载
scripts/install_hooks.py        跨平台 Hook 与全局 Git 链式钩子安装器
scripts/init_team.py            一键初始化 11 项技能与多岗位子代理
scripts/eval_skills.py          黄金评测校验与盲测打分工具（--list/--validate/--prompt/--score）
scripts/verify_ready.py         8 项提交前机械检查（纯标准库，支持 --json）
tests/                          154 项隔离单元与集成测试（绝不触碰真实宿主配置）
```

</details>

<details>
<summary><strong>附录：可选辅助脚本与校验器（日常开发非必需）</strong></summary>

以下工具仅在需要盘点文档、预检并发写入冲突、汇总周评审或运行规则校验时按需使用：

- [`scripts/status.py`](scripts/status.py)：查看本仓状态或只读探测陌生项目入口（快捷入口：`bash run project` / `.\run.cmd project`）。
- [`scripts/root_triage.py`](scripts/root_triage.py)：只读盘点目录结构与 Markdown 文档分布。
- [`scripts/dispatch_check.py`](scripts/dispatch_check.py)：多人或多 Agent 并行前，用 `--scopes` 预检声明的写入路径是否重叠。
- [`scripts/team_review.py`](scripts/team_review.py)：按真实任务证据校验周评审 / 月度汇总 JSON。
- [`scripts/customer_signoff.py`](scripts/customer_signoff.py)：离线检查客户签收记录 JSON 的字段完整性。
- [`scripts/pytest_vitest_json.py`](scripts/pytest_vitest_json.py)：将 `pytest` 输出转换为 Vitest JSON 报告格式。
- [`templates/`](templates/)：可选项目契约与协作卡模板（`AGENTS.md`、`PRODUCT-STATUS.md`、`dispatch-brief.md`）。
- [`role-tools/`](role-tools/README.md)：10 个纯第一方 Python 校验脚本与判据说明（详见 [`role-tools/README.md`](role-tools/README.md)）。

</details>

## 致谢与许可

11 个工程 Skill 基于 MIT 开源协议，上游开源实践与许可证出处见 [`skills/UPSTREAM.md`](skills/UPSTREAM.md)：

- [`BMAD-METHOD`](https://github.com/bmad-code-org/BMAD-METHOD) · [`superpowers`](https://github.com/obra/superpowers) · [`gstack`](https://github.com/garrytan/gstack) · [`agent-skills`](https://github.com/addyosmani/agent-skills) · [`mattpocock/skills`](https://github.com/mattpocock/skills) · [`impeccable`](https://github.com/pbakaus/impeccable)

本仓库全部内容为纯本地第一方文件，不依赖外部云服务。
