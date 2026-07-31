# CineAgent v2

CineAgent 是基于火山引擎 AgentKit
`AgentkitAgentServerApp` 的双语 AI 短片导演。它保留 v1 已验证的确定性
制作状态机，同时增加 ADK Agent Server、Session、SSE、A2A、原生 Tool
Confirmation 和平台在线评测能力。

本公开仓库只包含当前 v2 实现，不包含旧版源码或其 Git 历史。为了避免与
既有私有部署的数据发生冲突，代码仍保留以下 v2 业务命名空间：

- v1 TOS Prefix：`cineagent/projects/`
- v2 TOS Prefix：`cineagentv2/projects/`
- v2 Sandbox Session：`cineagentv2-media-<project-id>-tos-v1`
- v2 veADK/Memory App Name：`cineagentv2`

## 两个接口

### 标准 Agent Server

标准接口供 veADK Studio、ADK 客户端、SSE、A2A 和 AgentKit 在线评测使用：

- `GET /list-apps`
- `GET /apps/{app_name}/app-info`
- `POST /apps/{app_name}/users/{user_id}/sessions`
- `POST /run`
- `POST /run_sse`
- `POST /invoke`（AgentKit CLI 兼容 SSE）
- A2A Agent Card 与 JSON-RPC

根 Agent 只能通过 `execute_cineagent_action` 使用业务能力。身份从 Agent
Server Session 取得，不能由 Tool 参数覆盖。图片、视频、Sandbox 归档和
拼接使用 ADK 原生 Tool Confirmation。

`evaluate_director_plan` 在 Agent 的 `before_agent_callback` 中直接调用
确定性 ActionService，避免根 Agent 对评测 JSON 添加说明或改写字段。

### 确定性 Action API

Web UI、自动化脚本和已有工作流使用：

```text
POST /actions/invoke
user_id: <owner>
session_id: <request-session>
Content-Type: application/json
```

它保留 v1 的 Pydantic 校验、所有权、状态机、人工审核、费用确认、错误码
和 JSON 响应契约。标准 Agent Server 的流式 `/invoke` 不应替代此接口。

## 工作流

```text
Brief
  -> 三镜头 DirectorPlan
  -> 三张故事板
  -> 逐镜人工审核
  -> 三个异步视频任务
  -> Sandbox 归档视频与尾帧
  -> Sandbox FFmpeg 拼接
  -> Manifest、评测与最终 MP4
```

所有客户端都必须以响应中的 `allowed_actions` 为事实来源。任何付费 Action
均需本次明确确认；故事板未全部批准时不能提交视频。

## 本地安装和验证

```bash
cd cineagent
uv sync --native-tls
uv run pytest -q
uv run python app.py
```

另一个终端验证协议：

```bash
curl -sS http://127.0.0.1:8000/list-apps
curl -sS http://127.0.0.1:8000/health

curl -sS \
  -X POST http://127.0.0.1:8000/actions/invoke \
  -H 'Content-Type: application/json' \
  -H 'user_id: learning_user' \
  -H 'session_id: cineagentv2-local' \
  --data '{"action":"list_projects","limit":20}'
```

Web UI：

```bash
cd web
npm ci
npm test -- --run
npm run build
npm run dev
```

Web BFF 只调用 `/actions/invoke`。浏览器通过 UserPool OIDC 登录，BFF
将已验证的 `issuer + sub` 映射为不可逆的 Runtime `user_id`；浏览器不能
接触 UserPool Client Secret、Runtime API Key、TOS 凭据或预签名 URL。

## 配置

模型、Knowledge、Mem0、TOS、视频和 Sandbox 使用 v1 已验证的环境变量。
新增可选变量：

```text
CINEAGENT_SESSION_DB_URL
```

未设置时 Agent Server 使用独立的进程内 SessionStore，适合本地验证和
单副本试运行。正式多副本环境应设置独立 PostgreSQL/MySQL 数据库 URL；
数据库凭据只进入 Runtime 托管环境变量，不写入仓库。

复制公开模板后再填写本地部署配置：

```bash
cp agentkit.example.yaml agentkit.yaml
```

`agentkit.yaml` 会被 AgentKit CLI 写入具体资源关联，已被 `.gitignore`
排除。任何 Runtime API Key、云端资源 ID 或真实 Endpoint 都不得提交。

## 发布

v2 使用独立的 AgentKit Runtime 与 veFaaS Web Application。真实
Runtime、函数、Endpoint、镜像和资源绑定只记录在本地受忽略的
`docs/deployment-record.md`；公开仓库提供
[`docs/deployment-record.example.md`](docs/deployment-record.example.md)
作为模板。

Web 通过北京地域 API Gateway 暴露 HTTPS 入口。付费故事板、视频和
Sandbox 操作仍要求用户在 Web 或 Agent Server 中逐次确认。

```bash
uv run agentkit launch
uv run agentkit status
```

发布后必须验证：

1. `/list-apps` 返回 `cineagentv2`；
2. Studio 能建立 Session 并连接；
3. `/actions/invoke` 能创建和恢复独立 v2 项目；
4. Agent Tool 的付费 Action产生原生确认，而非直接执行；
5. 在线评测能选择 v2 Runtime 并获得纯 JSON DirectorPlan；
6. TOS 中只写入 `cineagentv2/projects/`；
7. v1 Runtime、项目和 Web UI 仍可使用。

详细说明见：

- [架构](docs/architecture.md)
- [部署](docs/deployment.md)
- [公开发布](docs/public-release.md)
- [媒体流水线](docs/media-pipeline.md)
- [排障](docs/troubleshooting.md)
- [E2E 验收模板](docs/e2e-validation.example.md)
- [评测](evals/README.md)
