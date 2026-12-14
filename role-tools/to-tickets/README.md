# to-tickets

把讨论/需求拆成可执行工单 —— 把一段需求拆成带验收条件的工单，检查每条是否有 owner/验收口径

## Quick Start

```bash
python -X utf8 ticket_splitter.py <target> --json
```

## What this skill does

把一段需求拆成带验收条件的工单，检查每条是否有 owner/验收口径。

它会**自己量**，不听口头声称：每条结论必须有对应的机上判据，没量到的显式标「未覆盖」。

## When to use

- 该职责范围内的任何产出在**交付前**必须过这个校验器
- 有人声称「已完成」但没有证据时
- 接手他人产出、需要知道「哪里没验」时

## Directory

```
README.md                    本文件
ticket_splitter.py
                             校验器：本岗位「什么算做好」的机器判据
```

## Verify

```bash
python -X utf8 ticket_splitter.py <target> --json
```

退出码：0 = 全部合格；1 = 有不合格项。

## Design

1. **判据机器化**：形容词不算，必须能跑出 pass/fail
2. **双向如实**：坏输入必红、好输入必绿（否则就是空转）
3. **未覆盖要自报**：查不了的部分显式写「未覆盖」，不许省略
