# CineAgent 架构与关键概念

本文面向第一次接触 AgentKit、veADK 或 CineAgent 的读者，解释系统为什么
这样拆分，以及一次请求如何从浏览器走到最终 MP4。

## 1. 产品边界

CineAgent 是“受控的短片制作工作流”，不是一个收到 Prompt 后立即返回
视频的同步接口。它需要协调：

- 大语言模型生成结构化导演方案；
- 图片模型生成可人工审核的故事板；
- 视频模型执行分钟级异步任务；
- 人工逐镜批准或驳回；
- Sandbox 处理大文件、FFprobe 与 FFmpeg；
- TOS 保存跨请求、跨实例可恢复的状态和资产。

因此 Agent 的主要价值是**理解意图和编排工具**；状态机的主要价值是
**阻止越权、重复收费和虚假成功**。

## 2. 产品与框架的分工

### AgentKit

火山引擎的 Agent 运行与运营平台。本项目使用它托管 Runtime，并连接
Knowledge、Memory、CodeEnv Sandbox、Trace 和评测能力。

### veADK

Python Agent 开发框架。本项目用它定义导演 Agent、Instruction、Runner、
Session、Tool 和结构化输出。它运行在 AgentKit Runtime 内，但也可以本地
启动。

### AgentkitAgentServerApp

AgentKit SDK 提供的标准 Agent Server 封装。它把 veADK Agent 暴露为
Studio/ADK 可识别的 Session、SSE、A2A 和 `/invoke` 协议，并支持原生
Tool Confirmation。

### 方舟、TOS、UserPool、veFaaS

这些是被工作流调用的云产品：

- 方舟提供文本、图片和视频模型；
- TOS 保存状态与媒体；
- UserPool 提供 OIDC 用户登录；
- veFaaS 托管 Web 静态文件和 BFF；
- API Gateway 提供公网 HTTPS 入口。

## 3. 总体组件图

```mermaid
flowchart TB
    subgraph Clients["客户端"]
      Studio["veADK Studio / ADK / A2A"]
      Browser["React Web UI"]
    end

    IdP["UserPool / 外部 IdP"] --> Browser
    Browser --> Gateway["API Gateway"]
    Gateway --> Web["veFaaS Node Web Application"]
    Web --> Static["React SPA"]
    Web --> BFF["同域 BFF"]

    Studio -->|"UserPool JWT"| Server["AgentkitAgentServerApp"]
    BFF -->|"短期 UserPool JWT"| Actions["POST /actions/invoke"]
    Server --> Tool["execute_cineagent_action"]
    Tool --> Core["ActionService"]
    Actions --> Core

    Core --> Director["veADK Director Agent"]
    Director --> Model["方舟文本模型"]
    Director --> Knowledge["AgentKit Knowledge"]
    Director --> Memory["Mem0"]
    Core --> Image["方舟图片模型"]
    Core --> Video["方舟异步视频模型"]
    Core --> Store["ProjectStore"]
    Store --> TOS["私有 TOS"]
    Core --> Sandbox["CodeEnv Sandbox"]
    Sandbox <--> TOS
    Sandbox --> FFmpeg["FFmpeg / FFprobe"]
```

## 4. 双接口、单业务核心

### 标准 Agent Server

面向 veADK Studio、ADK 客户端、SSE、A2A 和 AgentKit 在线评测：

- `GET /list-apps`
- `GET /apps/{app_name}/app-info`
- `POST /apps/{app_name}/users/{user_id}/sessions`
- `POST /run`
- `POST /run_sse`
- `POST /invoke`
- A2A Agent Card 与 JSON-RPC

根 Agent 通过 `execute_cineagent_action` 调用业务能力。付费 Tool 在执行前
使用原生 Tool Confirmation。

### 确定性 Action API

面向 Web UI 和自动化：

```http
POST /actions/invoke
Content-Type: application/json
Authorization: Bearer <user-pool-id-token>
user_id: <derived-owner-id>
session_id: <request-session-id>
```

Action API 返回稳定 JSON，不依赖自然语言解析。它负责：

- Pydantic 输入输出校验；
- 项目所有权和用户隔离；
- 状态转换与乐观并发控制；
- 人工审核与费用门禁；
- 异步任务提交、查询和恢复；
- 资产下载授权、Manifest 和报告。

`ActionService` 是两类接口共同使用的唯一业务事实来源。Web BFF 不能把
Agent Server 的流式 `/invoke` 当作 Action API。

## 5. 一次 Web 请求如何流转

```mermaid
sequenceDiagram
    participant U as 用户
    participant W as React UI
    participant B as veFaaS BFF
    participant R as AgentKit Runtime
    participant S as TOS ProjectState

    U->>W: 点击允许的操作
    W->>B: POST /api/agent/action
    B->>B: 解密 Cookie、校验 Origin 和 Zod Schema
    B->>R: /actions/invoke + 短期 UserPool JWT
    R->>R: 校验 JWT，并由 iss + sub 派生 owner ID
    R->>S: 读取状态与 state_version
    R->>R: 校验所有权、阶段、费用确认
    R->>S: 条件写入新状态
    R-->>B: JSON + allowed_actions
    B-->>W: 安全响应
    W->>W: 重新渲染并决定是否轮询
```

浏览器不能覆盖 `user_id`、`session_id`、Runtime Endpoint 或鉴权头。OIDC
ID Token 只保存在 AES-256-GCM 加密的 `HttpOnly` Session Cookie 中，前端
JavaScript 无法读取。BFF 为每个请求生成可关联 Trace 的 Session ID；
Runtime 忽略来访者提供的 `user_id`，并把 JWT 的 `iss + sub` 重新派生为
相同的不可逆用户 ID。标准 Agent Server 路径和 `/run` 请求体中的用户 ID
也必须与该身份一致。

## 6. 状态、Session 与 Memory

这三个概念用途不同：

| 概念 | 保存什么 | 生命周期 |
|---|---|---|
| ProjectState | Brief、Shot、审核、任务 ID、资产引用、阶段 | 项目全生命周期 |
| Agent Session | 对话上下文和 Tool 调用上下文 | 一段对话 |
| Mem0 | 用户跨项目审美偏好 | 跨会话、跨项目 |

项目资产绝不能写入长期 Memory。Agent Server Session 丢失时，对话历史可能
消失，但项目仍能通过 `project_id` 从 TOS 恢复。

本地默认使用进程内 SessionStore。多副本正式环境应配置
`CINEAGENT_SESSION_DB_URL`，使用独立 PostgreSQL/MySQL 数据库。

## 7. 项目状态和对象布局

项目状态使用 `state_version` 与 TOS ETag 条件写入，避免两个请求互相覆盖。
对象逻辑布局如下；实际根 Prefix 由实现和部署配置决定，客户端不应拼接：

```text
<project-root>/<project_id>/
├── state/project.json
├── storyboards/
├── clips/
├── last-frames/
├── archive-jobs/
├── worker/
├── final/
└── reports/
```

每个项目使用独立 Sandbox Session，并只挂载自己的 TOS Prefix。Runtime
只编排和读写小型 JSON；大文件下载、校验、上传和 FFmpeg 都在 Sandbox
执行。

## 8. 状态机和 allowed_actions

```mermaid
stateDiagram-v2
    [*] --> plan_ready: create_project
    plan_ready --> storyboards_ready: generate_storyboards
    storyboards_ready --> storyboards_ready: reject / regenerate
    storyboards_ready --> storyboards_approved: approve all
    storyboards_approved --> videos_submitted: submit video tasks
    videos_submitted --> videos_ready: archive all clips
    videos_ready --> assembled: submit / refresh assembly
    assembled --> assembled: report / download
```

服务端同时检查项目阶段、单个异步任务状态、资产完整性和外部资源状态，
然后返回 `allowed_actions`。UI 只根据该字段启用操作。若服务端返回 409，
客户端重新读取项目，而不是盲目重试写操作。

## 9. 人工审核与费用安全

- 故事板未全部批准时，视频 Action 不会出现在 `allowed_actions`；
- 图片、视频和 Sandbox 操作分别确认，不保存全局授权；
- Agent Server 使用 Tool Confirmation；
- Web 使用确认对话框产生本次请求的字面量 `true`；
- 恢复 Tool 执行时，确认 Payload 必须与原参数完全一致；
- `queued`、`running` 和前端轮询超时都不能解释为失败或成功。

## 10. 可观测性

Runtime 使用 OpenTelemetry 自定义 Span 和结构化日志。建议至少记录：

- action、project ID、user ID 的非敏感标识；
- stage、task status、耗时和错误码；
- Runtime、模型、Knowledge、Memory、Sandbox 的调用层级；
- BFF request ID 与 Runtime session ID 的关联。

日志不得包含 API Key、AK/SK、Cookie、Client Secret、模型临时 URL 或
预签名 URL。

## 11. 评测边界

AgentKit 在线/离线评测用于衡量 DirectorPlan 的结构、Brief 对齐、叙事、
连续性和安全性。评测 Action 是无副作用的：不会创建项目、图片、视频、
TOS 媒体或 Sandbox 任务。

本地 `project_evaluation.py` 验证真实交付，包括审批顺序、任务状态、TOS
哈希、媒体规格和 Manifest 安全。模型评测与交付验证关注的问题不同，必须
同时保留。
