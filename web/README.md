# CineAgent v2 Web

CineAgent v2 Web 是 Agent Server Runtime 的制作工作台。React 页面只调用
同一个 veFaaS Web Application 中的 BFF；UserPool Client Secret、Runtime
API Key、用户的原始 OIDC `sub` 和临时模型 URL 都不会进入浏览器构建产物。

## 功能

- UserPool OIDC Authorization Code + PKCE 登录、退出与 8 小时签名
  Cookie；
- 项目列表、按 ID 恢复项目、新建三镜头导演方案；
- 故事板预览、逐镜头批准/驳回及按意见重生成；
- 顺序提交视频、查询异步状态、失败重试；
- Sandbox 归档、失败归档重试与 FFmpeg 拼接；
- 最终 MP4、Manifest 和评测报告的临时授权访问；
- 中文/英文界面，以及新建项目时独立选择的作品语言；
- 图片、视频和 Sandbox 操作逐次费用确认；
- 20 分钟自动轮询上限和手动刷新恢复。

浏览器根据当前界面语言为 Runtime Action 添加 `response_locale`。新建
项目还会提交 `content_locale`；作品语言创建后不可更改，切换界面语言
不会翻译或改写已有项目内容。

## 本地验证

要求 Node.js 20.19–22。仓库只保留 `package-lock.json`：

```bash
cd web
npm ci
npx playwright install chromium
npm run test
npm run build
npm run test:e2e
```

`npm run test:e2e` 负责浏览器交互回归；它不应默认调用会产生费用的真实
图片或视频模型。真实云端全链路按本文“真实 E2E 验收”章节人工执行。

复制 `.env.example` 为 `.env.local`，填写 Runtime Endpoint、Runtime API
Key、至少 32 字节的随机 Session Secret，以及 veFaaS 公网地址。随后只需
提供 UserPool ID 和该 UserPool 下的 Client ID：

```bash
cd cineagent
uv run python web/scripts/configure-userpool-auth.py \
  --user-pool-id '<user-pool-id>' \
  --allowed-client-id '<user-pool-client-id>'
```

脚本使用当前 `VOLCENGINE_ACCESS_KEY`、`VOLCENGINE_SECRET_KEY` 和可选
Session Token 调用 Identity 控制面，验证归属关系、解析 UserPool 域名与
Client Secret（公开客户端可能为空）、登记 `/api/auth/callback`，然后以
`0600` 权限更新受 Git 忽略的 `.env.local`。Client Secret 不会打印到
终端。已部署项目的公网地址从 `.vefaas/config.json` 自动读取；首次部署
尚无该文件时再显式传入 `--base-url`。

本地完整 OIDC 调试时，必须把一个可从 UserPool 回调到本机的 HTTPS 地址
作为 `--base-url`；只调试 React 页面可使用 `npm run dev:ui`。启动与
veFaaS 相同的本地 Web Server：

```bash
npm run dev
```

`npm run dev` 会先构建 React，再用和 veFaaS 相同的 Node HTTP Server
同时提供静态页面与 BFF。访问 `http://localhost:8000`。仅调试前端且不
调用 BFF 时，可使用 `npm run dev:ui`。

本地 HTTP Session Cookie 会省略 `Secure`，但 UserPool 的正式回调应使用
HTTPS；
非 localhost 环境始终设置 `HttpOnly; Secure; SameSite=Strict`。

页面刷新后应通过 `get_project` 恢复项目，不依赖浏览器内存。预签名 URL
只保存在当前 Query 生命周期，过期后重新申请，不写入 Local Storage。

## BFF 安全边界

- `GET /api/auth/login`、`GET /api/auth/callback`、
  `POST /api/auth/logout`、`GET /api/auth/session` 和
  `POST /api/agent/action` 是唯一业务接口。
- 登录事务使用 10 分钟、`HttpOnly; SameSite=Lax` 的签名 Cookie，并校验
  OAuth state、OIDC nonce、PKCE verifier、issuer、签名和 audience。
- 所有写请求必须带同源 `Origin`。
- 浏览器请求由 Zod 严格校验，额外的 `user_id`、`session_id`、
  Runtime Endpoint 或鉴权字段会被拒绝。
- BFF 将已验证的 `issuer + sub` 进行 SHA-256 映射，注入稳定且不可逆的
  `user_<32 hex>` Runtime identity；每次请求生成
  `ui-<cookie-session>-<request-id>` Runtime session ID。
- 旧口令版以 `learning_user` 创建的项目不会自动转给新 OIDC 身份；这可
  防止认证切换时扩大数据访问。需要保留旧项目时应单独执行受审计的所有者
  迁移，不得把所有 UserPool 用户统一映射回 `learning_user`。
- 付费 Action 只接受字面值 `true`；UI 只会在当前确认框提交该值。
- BFF 日志仅记录 request ID、Action、状态和耗时，不记录请求正文、
  密钥、预签名 URL或模型临时 URL。

## veFaaS Web Application 部署

Web 使用 veFaaS Native Node.js 20 Web Application。单个函数同时提供：

- React `dist/` 静态文件和客户端路由 fallback；
- `/api/health` 与 `/healthz` 健康检查；
- `/api/auth/*` 登录、Session 与退出；
- `/api/agent/action` 同域 BFF。

服务监听 `0.0.0.0:${_FAAS_RUNTIME_PORT}`；本地没有该变量时使用
`PORT` 或 8000。`build:vefaas` 会把 React 产物和 BFF 依赖打包到受忽略
的 `.vefaas-output/`：

```bash
npm ci
npm run build:vefaas
```

首次发布使用 veFaaS CLI 0.3.1：

```bash
npx @volcengine/vefaas-cli@0.3.1 deploy \
  --newApp cineagentv2-web \
  --gatewayName veadk-frontend-gw \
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

若首次 `deploy` 已上传代码但在发布阶段提示 `Function ... not deployed`，
不要重复创建应用；对生成的 Function ID 执行 `fn release` 即可。

正式 veFaaS 应用需要配置：

```text
AGENTKIT_RUNTIME_ENDPOINT
AGENTKIT_RUNTIME_API_KEY
CINEAGENT_UI_SESSION_SECRET
CINEAGENT_UI_COOKIE_TTL_SECONDS=28800
CINEAGENT_PUBLIC_BASE_URL
CINEAGENT_OIDC_USER_POOL_ID
CINEAGENT_OIDC_ALLOWED_CLIENT_ID
CINEAGENT_OIDC_ISSUER
CINEAGENT_OIDC_CLIENT_ID
CINEAGENT_OIDC_CLIENT_SECRET
CINEAGENT_OIDC_REDIRECT_URI
CINEAGENT_OIDC_SCOPES=openid profile email
CINEAGENT_OIDC_HTTP_TIMEOUT_SECONDS=10
```

其中 `CINEAGENT_PUBLIC_BASE_URL` 到 `CINEAGENT_OIDC_SCOPES` 的八项由
`configure-userpool-auth.py` 管理；OIDC HTTP 超时可选，未配置时默认为
10 秒。敏感变量不得使用 `VITE_` 前缀。可通过 `env import --replace`
从本地 `.env.local` 导入，导入后必须执行一次 `fn release`。

典型发布配置：

```text
Region: cn-beijing
Application: cineagentv2-web
Application ID: <application-id>
Function ID: <function-id>
Runtime: native-node20/v1
Command: node server.mjs
Port: 8000
Request timeout: 300 seconds
Minimum instances: 0 for learning; 1 for production latency
APIG route timeout: 300 seconds
Endpoint: <https-endpoint>
```

实际 Function ID、revision、APIG 服务和域名记录在本地受忽略的
`../docs/deployment-record.md`，公开记录模板为
`../docs/deployment-record.example.md`。API Key、Cookie Secret、登录
哈希和临时 URL 不写入仓库。

`Dockerfile` 仅作为本地或未来自定义镜像回退路径，不是当前云端发布
方式，也没有为 Web 创建 CR Repository。

## 发布验收

1. `/api/health` 返回 200，响应包含 CSP、`nosniff` 和
   `Referrer-Policy`。
2. 错误 state/nonce、过期登录事务、篡改或过期 Session Cookie、跨站
   写请求均被拒绝。
3. 两个不同 UserPool 用户映射出不同 Runtime `user_id`；登录后只能列出
   当前身份在 v2 命名空间内的项目，既看不到其他用户项目，也看不到 v1
   项目。
4. 创建一个不触发图片/视频费用的测试项目，并按
   `runtime_session_id` 在 Runtime 控制台找到 Trace。
5. 只在人工确认后执行故事板、视频和 Sandbox 付费操作。
6. 检查 veFaaS 日志和浏览器构建产物中没有 API Key、预签名 URL
   或模型临时 URL。

## 真实 E2E 验收

当 Runtime、双语 Prompt、图片/视频模型、Sandbox Worker、归档状态机或
Web 工作流发生变化时，使用独立项目完成：

1. 登录并创建英文项目，确认导演方案、三个 Shot 和作品语言均为英文；
2. 生成三张故事板，至少验证一次驳回、按意见重生成和再次批准；
3. 顺序生成三个真实视频，每个任务成功后分别归档；
4. 如果归档失败，确认页面显示 `Retry archive`，重新确认费用后重试；
5. 三段均显示 `Archived to TOS` 后提交自动剪辑；
6. 生成 Manifest 和评测，确认最终播放器可加载；
7. 请求 MP4、Manifest 和评测下载，确认 BFF/Runtime 均返回 200；
8. 在最终项目页切换中文和英文，确认界面变化但作品内容不被重写；
9. 在 Runtime 控制台按 `ui-...` Session ID 检查完整 Trace；
10. 检查 BFF 与 Runtime 日志中没有凭据或临时 URL。

v1 在 2026-07-29 的历史验收结果仅作为迁移参考，不能视为 v2 验收。
v2 必须使用独立项目重新完成真实 E2E，并把结果写入本地受忽略的
`../docs/e2e-validation.md`。公开验收模板见
[`../docs/e2e-validation.example.md`](../docs/e2e-validation.example.md)。

## 回滚

- 前端：将 veFaaS 流量切回上一已验收函数 revision。
- Runtime：恢复上一可用镜像和配置；本次新增 Action 向后兼容，不
  删除项目数据。
- 不修改或删除 Knowledge、Mem0、Sandbox、私有 TOS Bucket 和媒体
  产物。
