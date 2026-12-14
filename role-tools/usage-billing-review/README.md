# usage-billing-review

用量与计费审查 —— 检查计费口径：计量点/单位/边界/免费额度是否定义

## Quick Start

```bash
python -X utf8 billing_lint.py <target> --json
```

## What this skill does

检查计费口径：计量点/单位/边界/免费额度是否定义。

它会**自己量**，不听口头声称：每条结论必须有对应的机上判据，没量到的显式标「未覆盖」。

## When to use

- 该职责范围内的任何产出在**交付前**必须过这个校验器
- 有人声称「已完成」但没有证据时
- 接手他人产出、需要知道「哪里没验」时

## Directory

```
README.md                    本文件
billing_lint.py
                             校验器：本岗位「什么算做好」的机器判据
```

## Verify

```bash
python -X utf8 billing_lint.py <target> --json
```

退出码：0 = 全部合格；1 = 有不合格项。

## Design

1. **判据机器化**：形容词不算，必须能跑出 pass/fail
2. **双向如实**：坏输入必红、好输入必绿（否则就是空转）
3. **未覆盖要自报**：查不了的部分显式写「未覆盖」，不许省略
