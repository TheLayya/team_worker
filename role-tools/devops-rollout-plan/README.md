# devops-rollout-plan

发布与回滚计划 —— 检查部署步骤、回滚步骤、灰度比例、观察指标、回滚触发和责任人。

## Quick Start

```bash
python -X utf8 rollout_lint.py <target> --json
```

## What this skill does

在同一份 Markdown 中用 `- 部署步骤: ...` 和 `- 回滚步骤: ...` 分别写出可执行的操作（如具体命令，或明确的 CI 作业及参数），并另填回滚触发条件。字段值和字段名写在同一行。

校验器检查六项字段是否齐全且非空，不运行部署或回滚命令。标记 `- release_ready: true`（或 `- release-readiness: true`）时，还必须提供同一文件中的 `- deployment_evidence: ev-数字`、`- rollback_evidence: ev-数字`、`- rollback_health_evidence: ev-数字`；门禁只校验引用格式，不查询证据是否真实存在。未声明 release-ready 的纯计划保持原有规则。通过后仍需复核同一发布版本的部署验证和回滚演练证据。

## When to use

- 该职责范围内的任何产出在**交付前**必须过这个校验器
- 有人声称「已完成」但没有证据时
- 接手他人产出、需要知道「哪里没验」时

## Directory

```
README.md                    本文件
rollout_lint.py
                             校验器：本岗位「什么算做好」的机器判据
```

## Verify

```bash
python -X utf8 rollout_lint.py <target> --json
```

退出码：0 = 全部合格；1 = 有不合格项。

## Design

1. **判据机器化**：形容词不算，必须能跑出 pass/fail
2. **双向如实**：坏输入必红、好输入必绿（否则就是空转）
3. **未覆盖要自报**：查不了的部分显式写「未覆盖」，不许省略
