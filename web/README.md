# CineAgent Web UI

`web/` 是 CineAgent 的引导式制作工作台。它由 React SPA 和同域 Node.js
BFF 组成，并作为一个 veFaaS Web Application 部署。

```mermaid
flowchart LR
    Browser["浏览器"] --> Web["veFaaS Node Web"]
    Web --> Static["React dist"]
    Web --> BFF["/api/* BFF"]
    BFF --> Runtime["AgentKit /actions/invoke"]
    UserPool["UserPool OIDC"] --> BFF
```

浏览器 JavaScript 不会接触 UserPool Client Secret、UserPool ID Token、
TOS 凭据、用户原始 OIDC `sub` 或模型临时 URL。短期 ID Token 只存在于
服务端生成的 AES-256-GCM 加密 `HttpOnly` Cookie 中。

## 功能

- UserPool OIDC Authorization Code + PKCE 登录和退出；
- 当前用户头像/名称菜单、审美偏好和中英文界面；
- 项目列表、按 ID 恢复和新建中英文作品；
- DirectorPlan 与三个 Shot 展示；
- 分镜预览、逐镜批准/驳回和按意见重生成；
- 视频顺序提交、状态刷新和失败重试；
- Sandbox 归档、自动剪辑和状态恢复；
- 最终 MP4、Manifest 和评测报告访问；
- 图片、视频和 Sandbox 的逐次费用确认。

作品语言在创建时由 `content_locale` 决定，之后不可更改。界面语言通过
`response_locale` 控制，不会翻译或改写已有项目内容。

## 技术栈

- React、Vite、TypeScript；
- React Router；
- TanStack Query；
- Zod；
- Vitest 与 Playwright；
- Node.js 原生 HTTP BFF；
- veFaaS Native Node.js 20。

## 本地开发

要求 Node.js 20.19–22：

```bash
cd web
cp .env.example .env.local
npm ci
npx playwright install chromium
npm run check
npm run test:e2e
```

`npm run test:e2e` 默认不得调用真实图片或视频模型。

本地使用与 veFaaS 相同的 Node Server：

```bash
npm run dev
```

它先构建 React，再在 `http://localhost:8000` 同时提供静态页面与 BFF。
只调试 UI 时可以运行：

```bash
npm run dev:ui
```

完整 OIDC 调试需要一个 UserPool 能回调的 HTTPS 地址。正式环境始终使用
`HttpOnly; Secure; SameSite=Strict` Session Cookie；localhost HTTP 调试
会省略 `Secure`。

## UserPool OIDC

先填写 Runtime、Session Secret 与公开 Base URL，再运行：

```bash
uv run python web/scripts/configure-userpool-auth.py \
  --user-pool-id '<user-pool-id>' \
  --allowed-client-id '<user-pool-client-id>'
```

脚本从环境变量读取 `VOLCENGINE_ACCESS_KEY`、
`VOLCENGINE_SECRET_KEY` 和可选 Session Token，验证 UserPool/Client
关系、解析 OIDC 配置、登记 `/api/auth/callback`，并用 `0600` 权限写入
`.env.local`。Client Secret 不会打印。

## BFF 接口

- `GET /api/auth/login`
- `GET /api/auth/callback`
- `GET /api/auth/session`
- `POST /api/auth/logout`
- `POST /api/agent/action`
- `GET /api/health`

BFF 的安全规则：

- 登录事务校验 OAuth state、nonce、PKCE、issuer、签名和 audience；
- BFF 使用短期 UserPool ID Token 调用 Custom JWT Runtime，不保存长期
  Runtime API Key；
- 写请求必须通过同源 `Origin` 检查；
- Zod 使用严格 Schema，拒绝额外身份或 Endpoint 字段；
- 将 `issuer + sub` 哈希为稳定、不可逆的 Runtime 用户 ID；
- Runtime 重复校验 JWT，并拒绝 Path、Body 或 Header 中不一致的用户 ID；
- 每次请求生成 `ui-<session>-<request>` Runtime session ID；
- 付费字段只接受当前确认框产生的字面值 `true`；
- 日志只记录 request ID、Action、状态和耗时。

## UI 状态规则

- `allowed_actions` 是按钮状态的唯一事实来源；
- 写请求完成后重新获取项目；
- 409 时读取最新状态，不自动重放写请求；
- 视频任务每 15 秒轮询，归档和拼接每 5 秒；
- 页面隐藏时降为 30 秒；
- 连续轮询 20 分钟后停止，并提供手动刷新；
- 轮询超时不解释为任务失败；
- 预签名 URL 过期后重新申请，不写入 Local Storage。

## veFaaS 构建与部署

```bash
npm ci
npm run build:vefaas
```

`.vefaas-output/` 包含 React 构建产物、Server 和 BFF 依赖。典型首次部署：

```bash
npx @volcengine/vefaas-cli@0.3.1 deploy \
  --newApp cineagent-web \
  --gatewayName cineagent-web-gateway \
  --region cn-beijing \
  --buildCommand "npm run build:vefaas" \
  --outputPath .vefaas-output \
  --command "node server.mjs" \
  --port 8000 \
  --memory 1024 \
  --cpu 500 \
  --minInstance 0 \
  --maxInstance 10 \
  --yes
```

服务端环境变量见 `.env.example`。敏感变量不得使用 `VITE_` 前缀。

### API Gateway 必检项

部署后关闭路由级自定义超时：

```text
AdvancedSetting.TimeoutSetting.Enable=false
```

优先通过 veFaaS CLI 回读并筛选当前 Web Route，在仓库根目录执行门禁：

```bash
WEB_GATEWAY_ID='<gateway-id>'
WEB_ROUTE_NAME='<route-name>'

npx --yes @volcengine/vefaas-cli@0.3.1 gateway routes \
  --gateway-id "$WEB_GATEWAY_ID" \
  --region cn-beijing \
  -o json \
  | uv run python scripts/verify_apig_timeout.py \
      --route-name "$WEB_ROUTE_NAME"
```

也可以校验控制台或正式 OpenAPI 回读的完整 Route JSON：

```bash
uv run python scripts/verify_apig_timeout.py /path/to/private-route.json
```

函数 Request Timeout 与路由 Timeout 是两个独立配置。路由若误设为极短
时间，即使函数允许 300 秒，也会出现 504。每次部署后都必须读取路由配置
验收。

## 发布验收

1. `/api/health` 返回 200 和安全响应头；
2. UserPool 登录、Session 和退出成功；
3. 不同用户只能看到自己的项目；
4. 创建中英文 DirectorPlan，并在 Runtime Trace 找到 Session；
5. UI 按 `allowed_actions` 控制所有按钮；
6. 费用取消不会发起付费请求；
7. 页面刷新后能够从 Runtime 恢复进度；
8. 浏览器构建产物和日志中没有敏感值；
9. API Gateway 路由级自定义超时已关闭。

真实图片、视频和 Sandbox 验收使用
[E2E 模板](../docs/e2e-validation.example.md)。

## 回滚

- 将 veFaaS 流量切回上一已验收 Revision；
- 保留 Runtime、TOS 项目和外部任务，不删除数据；
- 回滚后验证登录、项目列表和一个既有项目；
- 根因修复后发布新的不可变 Revision。
