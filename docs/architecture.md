# CineAgent v2 架构

## 双接口、单业务核心

```mermaid
flowchart LR
    Studio["veADK Studio / ADK / A2A"] --> AS["AgentkitAgentServerApp"]
    Eval["AgentKit Online Evaluation"] --> AS
    UserPool["UserPool / External IdP"] --> Browser["浏览器"]
    Browser --> APIG["API Gateway"]
    APIG --> Web["veFaaS Web Application"]
    Web --> Static["React dist / SPA fallback"]
    Web --> BFF["同域 BFF"]
    BFF --> API["POST /actions/invoke"]
    AS --> Tool["execute_cineagent_action"]
    Tool --> Core["ActionService"]
    API --> Core
    Core --> Director["veADK Director Agent"]
    Director --> KB["Knowledge"]
    Director --> Mem0["Mem0"]
    Core --> Ark["方舟图片/视频"]
    Core --> TOS["TOS v2 Prefix"]
    Core --> Sandbox["CodeEnv Sandbox"]
    Sandbox <--> TOS
```

`ActionService` 是唯一业务事实来源，负责 Pydantic 校验、项目所有权、
状态机、人工审核、费用门禁、异步任务、TOS 和报告。Agent Server 只负责
会话协议、Tool 调用、SSE、A2A 与原生确认。

veFaaS Web Application 是无状态 Native Node.js 20 服务。它同时提供 React
静态资源和 `/api/*` BFF，因此登录 Cookie、Origin 校验与 Runtime 调用
保持同源；项目状态仍全部位于 Runtime/TOS，不依赖函数实例本地磁盘。

## 身份和确认

- `/actions/invoke` 从受信任请求头读取 `user_id`、`session_id`。
- Web 使用 OIDC Authorization Code + PKCE；BFF 校验 UserPool ID Token
  后，将 `issuer + sub` 哈希成稳定的 `user_<32 hex>`，不在 Cookie 或
  Runtime 中保存原始 `sub`。
- Token Endpoint 使用 `client_secret_post`，请求限制为 10 秒；ID Token
  必须通过 UserPool JWKS 的签名非抵赖校验，以及 issuer、audience、
  nonce 和时效校验，才能建立本地 Session。
- OIDC Client Secret、Runtime API Key 和 Session Secret 只存在于 veFaaS
  运行时环境；浏览器仅持有 HttpOnly 签名 Session Cookie。
- Agent Tool 从 `ToolContext.user_id` 和 `ToolContext.session.id` 读取
  身份；Tool 参数中的身份、Runtime 地址和 Authorization 一律拒绝。
- 图片、视频、Sandbox 归档和拼接先调用
  `ToolContext.request_confirmation`。
- 恢复执行时确认 Payload 必须与原 Action 和参数完全一致；不一致时拒绝。
- Web API 仍使用字面量 `confirm_cost=true` 或
  `confirm_sandbox_cost=true`，由 BFF 的逐次确认框产生。

## 状态与资产隔离

v2 不迁移 v1 数据。即使 `project_id` 相同，对象路径也完全不同：

```text
tos://<bucket>/cineagentv2/projects/<project_id>/
├── state/project.json
├── storyboards/
├── clips/
├── last-frames/
├── archive-jobs/
├── worker/
├── final/
└── reports/
```

项目状态采用 `state_version` 和 TOS ETag 条件写入，防止多实例覆盖。每个
项目的 Sandbox Session 为：

```text
cineagentv2-media-<project-id>-tos-v1
```

Session 只挂载该项目的 v2 Prefix。Runtime 不下载、上传或 FFmpeg
处理中大型媒体。

TOS 客户端按以下顺序取得凭据：

1. 本地或托管环境中的显式 `TOS_ACCESS_KEY` / `TOS_SECRET_KEY`；
2. 平台注入的 Volcengine 临时凭据；
3. `RUNTIME_IAM_ROLE_TRN` 对应的实例角色凭据提供器。

显式凭据仅保存于本地受忽略的 `.env` 和 Runtime 托管环境，不能进入
镜像源码、Git、日志或响应。若未来为 Runtime Role 补齐最小 TOS 数据面
权限，可移除静态 TOS 凭据而无需改动业务接口。

## Agent Server Session

本地默认使用独立进程内 `ShortTermMemory`。设置
`CINEAGENT_SESSION_DB_URL` 后改用 veADK `DatabaseSessionService`，用于
正式多副本 Runtime。该数据库只保存 Agent Server 对话 Session；项目
状态仍以 TOS `ProjectState` 为准。

## 在线评测

AgentKit 平台对标准 Agent Runtime 发起 `evaluate_director_plan` 请求。
根 Agent 的前置回调识别该 Action，直接调用生产 Director Agent 并返回
紧凑 JSON，不经过协调 Agent 的二次自然语言生成。评测不会创建项目、
图片、视频、TOS 媒体或 Sandbox 任务。

DirectorPlan 首次结构校验失败时允许一次有界修复重试，要求重新生成完整
三镜头对象。第二次仍失败则返回安全的 422，不会把不完整结果写入项目或
评测集。

本地 `project_evaluation.py` 继续负责真实交付验证，包括审批顺序、视频
任务、TOS 哈希、Sandbox 拼接、最终媒体规格和 Manifest 敏感信息扫描。

## 状态机

```mermaid
stateDiagram-v2
    [*] --> plan_ready: create_project
    plan_ready --> storyboards_ready: generate_storyboards
    storyboards_ready --> storyboards_ready: reject / regenerate
    storyboards_ready --> storyboards_approved: approve all
    storyboards_approved --> videos_submitted: submit video tasks
    videos_submitted --> videos_ready: archive all clips
    videos_ready --> assembled: Sandbox assemble
    assembled --> assembled: report / download
```

客户端不能从 `stage` 自行推测可执行操作，必须使用 `allowed_actions`。
