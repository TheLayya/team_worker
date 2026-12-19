---
name: real-browser-qa
description: 用真实浏览器（Playwright / Chrome DevTools）在真实数据克隆隔离环境里逐按钮、多视口（1280/1440/390x844）验证页面交互、网络状态码、控制台零报错、刷新持久化与业务数值一致。用于前端/全栈交付验收、UI 回归测试、real browser QA 或 Playwright 实点验收。
license: MIT
---

# 真实浏览器与真数据验收（Real Browser QA）

**空库洁净室里 20 张漂亮截图，抓不到真实脏数据下的 5 层死锁、错 ID 404 和吞错假绿。** 只要改了界面或端到端流程，就必须用真实浏览器按真实用户路径点穿。

## 1. 先选对测试数据与环境

优先级从高到低：
1. **真实数据副本的隔离容器 / 测试库**（首选，用于状态类产品大版本或老数据升级验收）：完整还原存量记录、到期/离线/停用/孤儿/边界状态，所有写操作只在隔离副本进行，零触碰生产。
2. **项目真实本地服务 + 拟真种子数据**：包含空态、单条、多页、超长文本、特殊字符、失败态，禁止只塞 1 条“理想测试数据”。
3. **只读现网核验**（仅在获准时）：仅浏览、截图、核对资源哈希与只读接口返回，严禁写线上业务数据。

启动核验：先确认访问的是本次新版服务（检查页面标识、接口版本或 JS 资源哈希），避免测到旧进程或端口被其他服务占用。

## 2. 多视口与真实交互矩阵

至少覆盖桌面与手机两类视口（大改版同时覆盖 3 档）：

| 视口 | 必点必看清单 |
| --- | --- |
| `1280x720` 与 `1440x900` | 顶栏/侧栏是否换行重叠、表格列宽与 IP:端口/数字是否硬折行、按钮是否挤爆或重复、弹窗内容是否被裁切 |
| `390x844`（手机） | 抽屉开合、底部用户/操作菜单是否完整弹出不被遮挡或压扁、跳转后抽屉是否自动收起、有无横向滚动条 |

按真实用户顺序逐项实点（**真实导航与多角色铁律**）：
- **走真实侧栏、菜单与 Tab，严禁盲猜 URL 清单**：从登录首页点击真实可见导航入口进入各模块，禁止凭想象拼接 URL 冒充覆盖。
- **使用真实不同角色账号**：分别用管理员、带真实业务数据的普通成员及受限角色登录验证权限隔离与菜单可见性，**严禁拿管理员账号冒充普通成员视角**。
- **增 → 查 → 改（保隐藏字段）→ 刷新后回读 → 删/撤销 → 边界清理**：至少完成 1 条真实写闭环（`mutating_requests > 0`）并整页刷新回读验证持久化；只读 URL 遍历一律不得签发 `PASS`。尤其要亲手点删除“到期 / 离线 / 待核实 / 孤儿”记录，验证不会卡死在死锁弹窗里。
- **负例与失败路径**：重复提交、非法输入、不存在 ID / 模拟 502 或断网时，确认页面给出真实中文错误、不弹假绿 toast、不丢用户输入。
- **筛选 / 搜索 / 分页 / 批量操作**：确认下拉选项值语义正确，批量操作状态与单条操作一致。

## 3. 机器硬门禁（不能只靠肉眼看图）

每次真实浏览器走查必须同时采集并断言：

1. **控制台零错误**：`console.error` 与 `pageerror` 为 `0`（已知无关第三方噪音须逐条说明，不可笼统忽略）。
2. **网络 4xx / 5xx 必须分桶定性**：将失败响应明确拆分为 **`same_origin_api_errors`（同源接口，阻断级）** 与 **`third_party_asset_errors`（外部静态资源，如失效 CDN 头像 403，须列出精确 URL 与前端降级兜底表现）**，避免误报或漏报。
3. **数值与状态交叉对账**：页面显示的汇总数字（如故障数、总额、数量、状态页流量）必须同时对照后端真实 API 响应与数据库落盘值一致——页面画着 20、接口实际是 10 时测试必须失败。
4. **可见文本零黑话/零泄露**：DOM 可见文本不含 `/api/...`、JSON 键名、裸合成 ID、凭据明文或硬编码 `"待确认"` 占位。
5. **刷新持久化与真实写证据**：所有写操作完成后执行整页刷新（`reload`），确认状态依然保持且记录 `mutatingRequests > 0`。
6. **页面遮挡与重复隐藏控件检查**：检查是否有陈旧引导/启用卡片挡住业务页、筛选栏在 `1280/1440` 是否竖排多行挤爆、非激活 Tab 是否在 DOM 中隐藏挂载数百个重复按钮。

### 可直接复用的 Playwright 采样监听片段

```js
const audit = { sameOriginApiErrors: [], thirdPartyAssetErrors: [], mutatingRequests: 0, consoleErrors: [], pageErrors: [], overflow: false, hiddenSaveButtons: 0 };
const appOrigin = new URL(baseUrl).origin;
page.on('console', (m) => { if (m.type() === 'error') audit.consoleErrors.push(m.text()); });
page.on('pageerror', (e) => audit.pageErrors.push(String(e)));
page.on('response', (res) => {
  const url = res.url(), status = res.status(), method = res.request().method();
  if (url.startsWith(appOrigin) && ['POST', 'PUT', 'PATCH', 'DELETE'].includes(method) && status < 400) audit.mutatingRequests++;
  if (status >= 400) {
    const entry = { method, status, url };
    if (url.startsWith(appOrigin)) audit.sameOriginApiErrors.push(entry);
    else audit.thirdPartyAssetErrors.push(entry);
  }
});
// Each route & viewport check:
Object.assign(audit, await page.evaluate(() => ({
  overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
  hiddenSaveButtons: [...document.querySelectorAll('button')].filter((b) => /保存|Save/.test(b.textContent || '') && b.offsetParent === null).length,
})));
```

## 4. 逐张审图与收尾清理

- 对关键页面、抽屉、弹窗、空态、错误态和 `390x844` 手机态留存高清截图，**必须亲自打开查看每张 PNG 截图**（禁止只检查“文件生成了”或脚本返回 0）。
- **严禁依据 Windows GBK 终端输出判界面乱码**：界面是否乱码只能以真实保存的 PNG 截图或 UTF-8 解码的 DOM 文本为准。
- 记录可复现证据：环境版本/资源哈希、输入、预期值、实测值、未覆盖范围。
- **收尾必清**：关闭自己启动的浏览器实例、临时隔离服务/容器和临时截图夹具，并确认端口已释放、没有遗留孤儿进程。

## 5. 反合理化速查

- “单测和 E2E Mock 都绿了” → Mock 不会给你真实的 404、CORS 403、CSS 压扁或旧 JS 缓存。
- “1920px 宽屏截图很好看” → 用户常用 1280/1440 笔记本和 390px 手机，必须三端实测。
- “现网看一眼没报错就行” → 没点删除到期记录、没测保存是否丢隐藏字段，就不算点穿业务闭环。
