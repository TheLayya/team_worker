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

Each page needs twelve evidence rows covering these combinations:

| Viewport | Empty | Seeded | Loading | Error |
|---|---:|---:|---:|---:|
| 1440x900 | required | required | required | required |
| 1280x720 | required | required | required | required |
| 390x844 | required | required | required | required |

Each row records the same candidate commit and `entryAssetHash`, screenshot hash, viewport, UA, data state, capture time, real visible navigation clicks and machine assertions. `typedUrl` must be `false`.

The manifest must also declare `projectRoot` or be run with `--expected-commit`. The gate compares `commit` with the actual Git `HEAD`. It rejects stale manifests, changed-page omissions, route-manifest omissions and any evidence row whose commit or asset hash differs.

Every screenshot row must declare `screenshotMime: image/png`. The gate decodes the PNG header and requires its width and height to equal the recorded viewport. A text file renamed to `.png` is blocked.

The `changedPages` list and `routeManifest` form a closed set. Every changed page must have a route and visible navigation label, and every listed route must have evidence. This prevents a new page from being silently omitted.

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

The gate can verify reviewer identity fields, timestamps, row keys and screenshot hashes. It cannot prove that a person really opened or understood an image. Those are human-review claims and remain subject to independent replay. Build, unit tests, file existence and HTTP 200 are supporting evidence only. They cannot replace a human visual review.

## Next migration validation

- Next different page:
- Same evidence matrix to repeat:
- New risk to check:
- Owner and due date:
