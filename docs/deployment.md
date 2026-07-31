# CineAgent v2 部署与回滚

## 发布边界

- 新建 v2 Runtime、CR Repository、Pipeline 和 veFaaS Web Application。
- 可复用已有 Knowledge、Mem0、CodeEnv Tool 和私有 TOS Bucket。
- TOS 仅使用 `cineagentv2/projects/`。
- 不更新、停止或删除 v1 Runtime 和 v1 Web。
- 不迁移 v1 项目。

## 发布前

```bash
cd cineagent
uv sync --native-tls
uv run pytest -q

cd web
npm ci
npm test -- --run
npm run build
```

从公开模板创建本地配置：

```bash
cp agentkit.example.yaml agentkit.yaml
```

确认本地 `agentkit.yaml` 中没有 Runtime API Key、模型 Key、AK/SK、
Token 或预签名 URL。`runtime_id` 在首次发布前应为 `Auto`。该文件包含
真实部署关联且已被 `.gitignore` 排除，不应强制添加到 Git。

## Runtime

```bash
cd cineagent
uv run agentkit whoami
uv run agentkit launch
uv run agentkit status
```

首次发布完成后保存 Runtime ID、镜像版本和 Endpoint，但不要提交真实
API Key。若 CLI 把 Key 写入 `agentkit.yaml`，立即转存到本地受忽略的
`.env`/密码管理器，并把 YAML 字段恢复为空字符串。

协议冒烟：

```bash
curl -sS "$CINEAGENTV2_ENDPOINT/list-apps" \
  -H "Authorization: Bearer $CINEAGENTV2_API_KEY"

curl -sS \
  -X POST "$CINEAGENTV2_ENDPOINT/actions/invoke" \
  -H "Authorization: Bearer $CINEAGENTV2_API_KEY" \
  -H 'Content-Type: application/json' \
  -H 'user_id: learning_user' \
  -H 'session_id: cineagentv2-cloud-smoke' \
  --data '{"action":"list_projects","limit":20}'
```

随后在 veADK Studio 连接 v2 Runtime，建立 Session 并发送一个读取项目
状态的请求。付费操作必须出现原生确认。

Runtime、镜像、Repository/Pipeline、Knowledge、Memory 和 Sandbox Tool
的真实标识记录在本地 `deployment-record.md`。公开模板见
[`deployment-record.example.md`](deployment-record.example.md)。

## SessionStore

本地和单副本冒烟可不设置 `CINEAGENT_SESSION_DB_URL`。正式多副本发布前，
创建 v2 独占 PostgreSQL/MySQL 数据库或 Schema，并以 Runtime 托管环境
变量注入 URL。不能与 v1 共用 Session 表。

## Web

v2 Web BFF 的 Runtime Endpoint 必须指向 v2，并调用
`/actions/invoke`。Web 作为 Native Node.js 20 代码包部署到北京
veFaaS，同时提供 React 静态资源和同域 BFF。

```bash
cd web
npm ci
npm run check
npm run build:vefaas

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

运行时环境变量：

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

先在受忽略的 `web/.env.local` 中保存 Runtime 配置和 Session Secret，
再使用 Identity 控制面解析 UserPool 配置：

```bash
uv run python web/scripts/configure-userpool-auth.py \
  --user-pool-id '<user-pool-id>' \
  --allowed-client-id '<user-pool-client-id>'
```

脚本会登记
`https://<web-host>/api/auth/callback`，并写入 issuer、Client ID 和 Client
Secret，不打印 Secret；已有部署的 Web Host 从 `.vefaas/config.json`
读取。部署者需具备 UserPool/Client 读取与 Client 更新权限。敏感值不得
使用 `VITE_` 前缀。

BFF 使用 `client_secret_post` 调用 Token Endpoint，并通过 UserPool
Discovery 返回的 JWKS 校验 ID Token 签名。OIDC 请求默认 10 秒超时；
生产环境不应把该值提高到 API Gateway 超时以上。

切换后每个 UserPool 用户会获得稳定、隔离的新 Runtime `user_id`。原
`learning_user` 项目不会自动出现；如确需迁移，应先备份项目状态，再以
明确的源/目标所有者执行一次性迁移并记录审计，不得使用共享固定身份。

云端使用 Native Node.js 20 代码包，构建输出为 `.vefaas-output`，启动
命令为 `node server.mjs`，端口为 `8000`。函数与 API Gateway 的请求超时
应覆盖 Runtime 最长同步请求；具体 Application ID、Function ID、Revision、
Gateway 和 HTTPS Endpoint 只写入本地部署记录。

导入完整 `.env.local` 后发布新的不可变函数 revision，再由同地域 API Gateway
暴露入口。函数 ID、revision 和 APIG 服务记录到本地受忽略的
`deployment-record.md`。任何 API Key、Cookie Secret、OIDC Client Secret
或临时授权 URL 都不写入 Git。

## 灰度验收

1. v1 和 v2 Runtime 同时为 Running。
2. Studio 仅连接 v2，标准 Session 与 SSE 正常。
3. v2 Web 创建一个独立项目并走完整真实链路。
4. v2 TOS Prefix 中有状态、故事板、三段视频、尾帧、最终 MP4 和报告。
5. v1 同名项目状态未变化。
6. AgentKit 在线评测能选择 v2 Runtime。
7. Runtime/BFF 日志没有凭据或临时 URL。

## 回滚

- Web：将 veFaaS 流量切回上一已验收函数 revision，或停止 APIG
  Web 路由。
- Runtime：Release 上一已验收 v2 镜像版本。
- 严重问题：停止 v2 流量，但保留 v2 TOS Prefix 供排障。
- 回滚不操作 v1，也不删除共享 Knowledge、Mem0、Sandbox Tool 或 Bucket。
