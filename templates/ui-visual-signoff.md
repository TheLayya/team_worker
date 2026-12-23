# UI visual signoff

Use this checklist for page, navigation, layout, style, modal, drawer or interaction changes. Keep the manifest and screenshots together under a temporary evidence directory or the project’s approved evidence location.

## Baseline and references

- Baseline commit:
- Candidate commit:
- Pages changed:
- Reference projects or pages reviewed:
- Reused principles:
- Deliberate tradeoffs and rejected template visuals:
- Primary user decision on each page:

## Evidence manifest

Create a JSON manifest and run:

```powershell
python -X utf8 -B scripts/ui_visual_gate.py <manifest.json>
```

Each page needs twenty evidence rows covering these combinations:

| Viewport | Empty | Seeded | Loading | Error |
|---|---:|---:|---:|---:|
| 3840x2160 | required | required | required | required |
| 2560x1440 | required | required | required | required |
| 1440x900 | required | required | required | required |
| 1280x720 | required | required | required | required |
| 390x844 | required | required | required | required |

Each row records the same candidate commit and `entryAssetHash`, screenshot hash, viewport, UA, data state, capture time, real visible navigation clicks and machine assertions. `typedUrl` must be `false`.

The manifest must also declare `projectRoot` or be run with `--expected-commit`. The gate compares `commit` with the actual Git `HEAD`. It rejects stale manifests, changed-page omissions, route-manifest omissions and any evidence row whose commit or asset hash differs.

Every screenshot row must declare `screenshotMime: image/png`. The gate decodes the PNG header and requires its width and height to equal the recorded viewport. A text file renamed to `.png` is blocked.

The `changedPages` list and `routeManifest` form a closed set. Every changed page must have a route and visible navigation label, and every listed route must have evidence. This prevents a new page from being silently omitted.

## Wide-screen container evidence

Every row records `viewportWidth`, `containerRect` (`left`, `right`, `width`), `sideGutters`, `utilizationRatio`, and `pageType` as `reading`, `workspace`, or `form_detail`.

- `workspace` and table pages must use materially more width at 2560 and 3840. A container below 55% utilization on those viewports is a failure.
- `reading` pages must keep the body column readable. A body container above 72% utilization on 2560 or 3840 is a failure.
- `form_detail` pages must not collapse into a narrow strip on desktop. Record the chosen width rule and the reason.
- Add a human note for every 4K screenshot. Record whether the page looked too narrow, too wide, or appropriately dense, and what was changed.

## Machine assertions

- [ ] No horizontal overflow (`scrollWidth`)
- [ ] No console errors, page errors or unhandled rejections
- [ ] No same-origin API errors
- [ ] No visible API paths, JSON keys, internal IDs or status codes
- [ ] No broken or stretched images
- [ ] Contrast checks pass
- [ ] One Token source is reported as consistent
- [ ] One valid `h1` and valid heading hierarchy
- [ ] Primary entrypoints are visible and not covered
- [ ] Container type and utilization are appropriate for the page
- [ ] 4K side gutters are intentional and recorded
- [ ] `visibleText` was captured from visible DOM text and rescanned by the gate for blacklisted technical terms
- [ ] Contrast violation entries have numeric ratio and threshold values in range

## Human review

- Submitter:
- Reviewer A, not submitter, with `openedAt`, row key and screenshot hash:
- Reviewer B, not submitter, with `openedAt`, row key and screenshot hash:
- Both reviewers opened every referenced screenshot: yes/no
- Blind review: yes/no
- Decision: PASS / FAIL / BLOCKED
- Findings and screenshot references:
- 4K visual finding and disposition:

The gate can verify reviewer identity fields, timestamps, row keys and screenshot hashes. It cannot prove that a person really opened or understood an image. Those are human-review claims and remain subject to independent replay. Build, unit tests, file existence and HTTP 200 are supporting evidence only. They cannot replace a human visual review.

## Next migration validation

- Next different page:
- Same evidence matrix to repeat:
- New risk to check:
- Owner and due date:
## Role lens / 角色核对

每个 changed page 都要填写一组 `roleLens`，固定包含 `end_user`、`manager`、`owner`。实际不存在的角色写 `applicable: false`，并填写 `notApplicableReason` 或 `roleEvidence`，不能用一个后台页面同时代替三种角色。

| 角色 | 当下情境 | 任务 | 要做的判断 | 成功结果 | 下一步动作 | 关键动作 | 证据路由 | 视口/数据状态 | 未覆盖项 |
|---|---|---|---|---|---|---|---|---|---|
| end_user | | | | | | | | | |
| manager | | | | | | | | | |
| owner | | | | | | | | | |

- [ ] 终端用户能找到入口、看懂文案、完成任务，页面没有技术黑话
- [ ] 管理者能批量处理、筛选状态、处置异常并理解权限边界
- [ ] 老板能做经营判断，看到风险、趋势、资源或结果摘要
- [ ] 页面层级、字段密度、默认筛选、按钮、空态、错误态和权限显示都能回指角色任务
- [ ] 关键动作可从真实可见导航到达，证据路由包含页面路线
- [ ] 人工审图确认第一眼符合角色心智，并记录不适用和未覆盖项

下一页迁移必须先提交 `nextMigrationValidation.roleEvidence`，至少写角色、任务、判断、证据路由和未覆盖项，再开始 UI 设计。
