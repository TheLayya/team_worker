# 检查架构决策记录（ADR）

准备提交一份技术决定时，可以先检查记录里是否写了背景、选择和影响。这个 Python 脚本只读文件，能指出哪一篇缺了哪一项，不会替你修改记录。

## 从仓库根目录试一次

准备好 Python 3。在仓库根目录新建一个空的 `adr-demo` 文件夹，把下面的内容用 UTF-8 保存为 `adr-demo/0001-remember-zoom.md`。

```markdown
Status: Proposed

## Context
标注员每次切到下一张图片，都要重新放大才能看清物体边缘。

## Decision
在当前标签页记住最近一次缩放比例，切换图片时沿用。

## Consequences
连续标注时少了一步操作，但切到大图时可能看不到全貌。
```

在**仓库根目录**运行，传入文件夹而不是单个文件：

```sh
python -X utf8 -B role-tools/architecture-decision-records/adr_validator.py adr-demo --json
```

- **原样运行**：`total` 和 `pass` 都是 `1`，`fail` 是 `0`，`verdict` 为 `ok`，退出码 `0`。
- **试着漏掉一项**：只在示例里删掉 `## Decision` 及其下的正文，再跑同一命令。`verdict` 变成 `needs_fix`，`details` 列出文件名和 `SECTION_MISSING: Decision`，退出码 `1`。

去掉 `--json` 可看中文摘要。把末尾的 `adr-demo --json` 换成 `--help` 可查参数；帮助示例里的脚本路径与本包不同，请沿用上面的 `role-tools/` 路径。

## 检查自己的记录

把 `adr-demo` 换成记录所在的目录。脚本只看该目录这一层的 `*.md`，跳过 `README.md` 和 `template.md`。没有可检查的记录时会报 `ADR_NO_RECORDS`，退出码也是 `1`。

- 文件名以四位数字和短横线开头，后接由小写英文字母或数字组成的词，词间用短横线连接，以 `.md` 结尾。
- 用 `Status:` 写状态，可选 `Proposed`、`Accepted`、`Deprecated`、`Superseded`、`Rejected`。
- 保留示例中的三个二级标题。每段正文去掉首尾空白后至少要有 20 个字符，否则会报 `SECTION_EMPTY`。

通过检查只说明格式符合要求。比如，脚本不会验证切换图片后缩放比例是否真的保留，也不会判断这项选择是否值得采用。
