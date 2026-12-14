# role-tools — 可公开的岗位校验器

本目录只含本项目自写的校验器引擎、`checks.json` 判据与中文说明，均为第一方代码。
各岗位的方法正文含第三方改编或上游许可来源，未随本次公开快照发布；需要完整方法时请按上游许可证另行取得。

用法（在本目录或任意绝对路径）：

```bash
python -X utf8 -B role-tools/<role>/<validator>.py <目标文件或目录> --json
```

退出码：0 = 全部合格；1 = 有未合格项或目标缺失。`--json` 输出每项判据的通过情况。
`checks.json` 是判据数据：每条含 `id`、`text` 与 `pattern`；校验器不联网、不执行目标代码。

| 目录 | 校验器 | 检查什么 |
| --- | --- | --- |
| api-designer | contract_lint.py | 类型、必填、错误码、幂等、PII |
| evidence-review | evidence_lint.py | 命令、回显、声称、局限 |
| usage-billing-review | billing_lint.py | 计量、单位、边界、免费额度 |
| network-engineering | net_plan_lint.py | 地址、路由、冗余、回滚 |
| devops-rollout-plan | rollout_lint.py | 灰度、指标、触发、责任人、发布/回滚 |
| building-accessible-ui | a11y_lint.py | 对比度、标签、键盘、焦点 |
| impeccable | ui_review.py | 对比度、焦点、间距、文案 |
| webapp-testing | web_test_plan.py | 步骤、预期、未覆盖、复现 |
| to-tickets | ticket_splitter.py | 负责人、验收、范围、目标 |
| architecture-decision-records | adr_validator.py | 文件名、章节、状态 |
