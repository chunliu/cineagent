# CineAgent 部署与回滚

本文给出一套可复用的生产部署顺序。真实资源 ID、Endpoint、镜像地址和
凭据只能写入受 Git 忽略的 `docs/deployment-record.md`。

## 1. 部署拓扑

```mermaid
flowchart LR
    Internet["浏览器"] --> APIG["API Gateway"]
    APIG --> Web["veFaaS Web Application"]
    Web --> Runtime["AgentKit Runtime"]
    Runtime --> Ark["方舟"]
    Runtime --> KB["Knowledge"]
    Runtime --> Mem["Mem0"]
    Runtime --> TOS["私有 TOS"]
    Runtime --> Sandbox["CodeEnv Sandbox"]
    Sandbox <--> TOS
```

建议在同一地域部署 Runtime、veFaaS、API Gateway、TOS 与 Sandbox，以
减少延迟和跨地域数据流动。示例命令使用 `cn-beijing`，请按账号可用地域
调整。

## 2. 资源清单

部署前准备：

- 火山引擎账号、AgentKit CLI 登录身份和最小权限角色；
- 方舟文本、图片和视频模型权限及 API Key；
- AgentKit Knowledge，上传 `knowledge/` 中的中英文规则；
- AgentKit Memory，Provider 使用 Mem0；
- 私有 TOS Bucket；
- CodeEnv Sandbox Tool，允许挂载目标 Bucket；
- UserPool 与允许登录的 OIDC Client；
- veFaaS Web Application 和 API Gateway；
- 多副本环境所需的 PostgreSQL/MySQL Session 数据库（可选）。

不要把旧 Runtime API Key、AK/SK、OIDC Client Secret、UserPool Token
或真实资源标识写入仓库。

## 3. 发布前验证

```bash
uv sync --native-tls
uv run python scripts/security_baseline.py --include-history
uv run pytest -q

cd web
npm ci
npm run check
npm run test:e2e
cd ..
```

创建本地 AgentKit 配置：

```bash
cp agentkit.example.yaml agentkit.yaml
```

`agentkit.yaml` 会被 CLI 回写具体资源关联，因此已被 `.gitignore` 排除。
发布前确认它没有进入 Git 索引。

## 4. 配置 Runtime

从 `.env.example` 选择并配置托管环境变量：

```text
MODEL_AGENT_API_KEY
MODEL_AGENT_NAME
MODEL_AGENT_API_BASE
MODEL_IMAGE_API_KEY
MODEL_IMAGE_API_BASE
MODEL_IMAGE_NAME
MODEL_VIDEO_API_KEY
MODEL_VIDEO_API_BASE
MODEL_VIDEO_NAME
AGENTKIT_SANDBOX_REGION
AGENTKIT_MEDIA_SANDBOX_TOOL_ID
CINEAGENT_STATE_BACKEND=tos
TOS_BUCKET
TOS_REGION
TOS_ENDPOINT
TOS_ACCESS_KEY
TOS_SECRET_KEY
CINEAGENT_SESSION_DB_URL
CINEAGENT_RUNTIME_IDENTITY_MODE=oidc_jwt
CINEAGENT_OIDC_ISSUER
CINEAGENT_OIDC_CLIENT_ID
CINEAGENT_OIDC_DISCOVERY_URL
```

图片或视频 Key 可以按代码中的回退规则复用文本模型 Key，但生产环境更
推荐独立密钥和配额。TOS 优先使用 Runtime IAM Role；只有角色暂不满足
数据面权限时才使用托管静态凭据。

在 `agentkit.yaml` 中关联：

- Knowledge；
- Mem0；
- CodeEnv Sandbox Tool；
- Runtime IAM Role；
- 环境变量和健康检查。

正式 Runtime 必须使用 UserPool Custom JWT：

```yaml
runtime_auth_type: custom_jwt
runtime_jwt_discovery_url: https://<user-pool-domain>/.well-known/openid-configuration
runtime_jwt_allowed_clients:
  - <user-pool-client-id>
```

`DiscoveryUrl` 和 Allowed Client 必须与 Web OIDC Client 完全一致。鉴权类型
不能在现有 Runtime 上原地修改时，创建新的 Custom JWT Runtime，完成
Web 切换和冒烟后保留旧 Runtime 作为限时回滚点。

## 5. 发布 AgentKit Runtime

```bash
uv run agentkit whoami
uv run agentkit launch
uv run agentkit status
```

保存 Runtime ID、镜像版本和 Endpoint 到本地部署记录。Custom JWT
Runtime 不生成长期 Runtime API Key。

设置本地只读冒烟变量：

```bash
export CINEAGENT_ENDPOINT='https://<runtime-endpoint>'
read -s 'CINEAGENT_ID_TOKEN?Short-lived UserPool ID Token: '
export CINEAGENT_ID_TOKEN
echo
```

协议冒烟：

```bash
curl -sS "$CINEAGENT_ENDPOINT/health" \
  -H "Authorization: Bearer $CINEAGENT_ID_TOKEN"

curl -sS "$CINEAGENT_ENDPOINT/list-apps" \
  -H "Authorization: Bearer $CINEAGENT_ID_TOKEN"

curl -sS \
  -X POST "$CINEAGENT_ENDPOINT/actions/invoke" \
  -H "Authorization: Bearer $CINEAGENT_ID_TOKEN" \
  -H 'Content-Type: application/json' \
  -H 'user_id: <sha256-derived-user-id>' \
  -H 'session_id: deployment-smoke-list' \
  --data '{"action":"list_projects","limit":20}'
```

再用 `/list-apps` 返回的应用名连接 veADK Studio，建立 Session 并验证
SSE。不要在冒烟阶段调用图片、视频或 Sandbox。

## 6. 配置 Web 与 UserPool

```bash
cp web/.env.example web/.env.local
```

Web 的服务端环境变量：

```text
AGENTKIT_RUNTIME_ENDPOINT
AGENTKIT_RUNTIME_AUTH_MODE=custom_jwt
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

任何敏感值都不能使用 `VITE_` 前缀，否则可能进入浏览器构建产物。旧
`AGENTKIT_RUNTIME_API_KEY` 只用于本地兼容尚未迁移的 key-auth Runtime，
正式部署应删除。

配置 UserPool：

```bash
uv run python web/scripts/configure-userpool-auth.py \
  --user-pool-id '<user-pool-id>' \
  --allowed-client-id '<user-pool-client-id>'
```

脚本从当前进程环境读取 `VOLCENGINE_ACCESS_KEY`、
`VOLCENGINE_SECRET_KEY` 和可选 Session Token，解析 OIDC 配置、登记
`https://<web-host>/api/auth/callback`，并以 `0600` 权限更新
`web/.env.local`。它不会打印 Client Secret。

## 7. 发布 veFaaS Web

```bash
cd web
npm ci
npm run build:vefaas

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

导入完整服务端环境变量后，发布新的不可变函数 Revision。函数运行时使用
Native Node.js 20，监听 `_FAAS_RUNTIME_PORT`。

### 超时配置

长链路至少涉及 Runtime 调用和 OIDC 回调。需要分别检查：

- veFaaS 函数 Request Timeout；
- API Gateway Upstream/Route Timeout；
- BFF 到 Runtime 的客户端超时；
- OIDC Token/JWKS 请求超时。

**CineAgent Web 的 API Gateway 路由必须关闭路由级自定义超时**
（`AdvancedSetting.TimeoutSetting.Enable=false`）。曾出现过路由被意外
设置为 0.3 秒、导致所有 `/api/agent/action` 返回 504 的情况。每次重新
部署或更新路由后都要重新读取配置确认，而不是只检查函数的 300 秒超时。

优先通过 veFaaS CLI 回读并筛选当前 Web Route，再直接执行自动门禁：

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

命令没有选中 Route 时，校验器会因输入为空而失败。也可以将控制台或正式
OpenAPI 返回的完整 Route JSON 保存到受 Git 忽略的临时文件，再执行：

```bash
uv run python scripts/verify_apig_timeout.py /path/to/private-route.json
```

校验器必须找到 `AdvancedSetting.TimeoutSetting` 且要求 `Enable` 严格为
`false`。字段缺失时也会失败，不能把未知状态解释成安全默认值。

## 8. Runtime 契约基线

公开 Runtime Action、标准端点、`ProjectState` 字段和状态枚举固定在：

```text
contracts/runtime-action-v1.json
```

依赖升级或 Runtime 重构必须先运行 `tests/test_contract_baseline.py`。有意
修改公开契约时，应创建新的契约版本并写明兼容和迁移策略，不能直接改写
既有版本来让测试通过。

## 9. 云端验收

先执行免费冒烟：

1. Runtime `/health`、`/list-apps`、`list_projects` 返回 200；
2. Web `/api/health` 返回 200，并包含 CSP、`nosniff` 与
   `Referrer-Policy`；
3. UserPool 登录、回调、Session 读取和退出成功；
4. 两个用户被映射为不同 Runtime 用户，不能互相读取项目；
5. 创建一个只生成 DirectorPlan 的中英文测试项目；
6. 在 Runtime 控制台通过 `ui-...` Session ID 找到 Trace；
7. Runtime 和 Web 日志没有凭据或临时 URL；
8. API Gateway 路由级自定义超时为关闭状态。

随后按照 [E2E 模板](e2e-validation.example.md) 执行付费验收：

- 生成、驳回、重生成和批准故事板；
- 顺序完成三个视频任务；
- 归档视频和尾帧；
- Sandbox 拼接；
- 播放/下载 MP4、Manifest 和评测结果。

## 10. 回滚

- Web：将流量切回上一已验收的 veFaaS Revision；
- Runtime：恢复上一已验收镜像和 AgentKit 配置；
- 数据：保留 TOS ProjectState 和媒体，回滚不删除项目；
- 外部资源：不删除 Knowledge、Mem0、Sandbox Tool 或 Bucket；
- 回滚后重新验证登录、只读项目列表和一个既有项目。

资源清理与回滚不同。需要下线整个环境时，按
[资源清理指南](cleanup.md) 的依赖顺序执行。
