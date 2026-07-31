# CineAgent

CineAgent 是一个基于火山引擎 AgentKit 和 veADK 构建的双语 AI 短片导演。
用户提交创意 Brief 后，系统会生成一个约 30 秒、三个镜头的导演方案，
并通过人工审核、图片生成、异步视频生成、媒体归档和自动剪辑，最终交付
MP4、项目 Manifest 与评测报告。

这个仓库包含完整的 Agent Runtime、Web 制作工作台、媒体 Worker、测试与
评测资产。它是一个独立项目，不依赖其他 CineAgent 仓库或历史版本。

> CineAgent 会调用可能产生费用的图片、视频和 Sandbox 服务。所有付费
> 操作都要求用户逐次确认；请在部署前设置预算、配额和最小权限。

## 能做什么

- 使用中文或英文创建短片，界面语言与作品语言可以独立选择；
- 将 Brief 转换为结构化的故事梗概和三镜头 Shot List；
- 生成三张故事板，支持逐镜批准、驳回和按意见重新生成；
- 按镜头提交并查询异步视频任务；
- 在 AgentKit CodeEnv Sandbox 中下载、校验、归档媒体并运行 FFmpeg；
- 在私有 TOS Bucket 中保存项目状态、素材、最终影片和报告；
- 通过 UserPool OIDC 登录 Web UI，并隔离不同用户的项目；
- 通过 veADK Studio、ADK/SSE、A2A 或确定性 Action API 使用 Runtime；
- 使用 AgentKit Trace、结构化日志、固定评测集和本地测试验证行为。

默认的学习与演示规格是：`30 秒 / 3 个镜头 / 16:9 / 单角色 / 单场景`。
这些约束刻意保持较小，使重点落在 Agent 工作流、状态恢复和安全门禁上。

## 一张图看懂系统

```mermaid
flowchart LR
    User["创作者"] --> Browser["React Web UI"]
    User --> Studio["veADK Studio / ADK 客户端"]
    IdP["UserPool / 企业身份源"] --> Browser
    Browser --> Web["veFaaS Web + BFF"]
    Web --> Runtime["AgentKit Runtime"]
    Studio --> Runtime

    Runtime --> Agent["veADK 导演 Agent"]
    Agent --> Knowledge["AgentKit Knowledge"]
    Agent --> Memory["Mem0 长期偏好"]
    Runtime --> Ark["方舟文本 / 图片 / 视频模型"]
    Runtime --> TOS["私有 TOS"]
    Runtime --> Sandbox["AgentKit CodeEnv Sandbox"]
    Sandbox <--> TOS
    Sandbox --> Media["FFmpeg / FFprobe"]
```

请求链路分为两类：

1. **对话式接口**由 `AgentkitAgentServerApp` 提供，面向 veADK Studio、
   ADK/SSE、A2A 和 AgentKit 在线评测。
2. **确定性 Action API**由 `ActionService` 提供，面向 Web UI 和自动化。
   它返回稳定 JSON，并负责状态机、所有权、人工审核和费用确认。

两类接口共享同一个业务核心，因此不会出现“聊天 Agent”和“Web 工作流”
各自维护一套规则的情况。详细设计见
[架构说明](docs/architecture.md)。

## 核心产品与技术

| 产品或技术 | 在项目中的职责 |
|---|---|
| 火山引擎 AgentKit | Runtime、Tool 关联、Knowledge、Memory、Sandbox、Trace 与评测 |
| veADK | Agent、Runner、Session、Tool Context、结构化输出与模型调用 |
| `AgentkitAgentServerApp` | 标准 Agent Server、SSE、A2A、Studio 连接和 Tool Confirmation |
| 火山方舟 | 文本推理、故事板图片和异步视频生成 |
| Mem0 | 保存跨项目审美偏好，不保存项目资产 |
| TOS | 项目状态与所有持久媒体的事实来源 |
| CodeEnv Sandbox | 受控下载、校验、归档和 FFmpeg 拼接 |
| veFaaS + API Gateway | 托管 React 静态资源和同域 BFF |
| UserPool OIDC | Web 登录和用户身份隔离 |
| React + TypeScript | 引导式制作界面 |
| Pydantic + Zod | Runtime 与浏览器边界的输入输出校验 |
| OpenTelemetry | 自定义 Span、Trace 关联和结构化日志 |

AgentKit 与 veADK 的区别可以简化为：**veADK 用来编写 Agent，AgentKit
用来托管、连接和运营 Agent**。方舟、TOS、UserPool 和 veFaaS 是工作流
调用的云产品，并不是 veADK 本身的一部分。

## 制作流程

```mermaid
stateDiagram-v2
    [*] --> plan_ready: 创建项目
    plan_ready --> storyboards_ready: 生成故事板
    storyboards_ready --> storyboards_ready: 驳回并重新生成
    storyboards_ready --> storyboards_approved: 全部批准
    storyboards_approved --> videos_submitted: 提交视频任务
    videos_submitted --> videos_ready: 归档全部片段
    videos_ready --> assembled: Sandbox 自动剪辑
    assembled --> assembled: 生成报告和下载
```

客户端不能只根据 `stage` 猜测下一步。Runtime 会为每个项目返回
`allowed_actions`，它是按钮状态和自动化决策的唯一事实来源。视频模型和
Sandbox 都是异步能力；`queued` 或 `running` 不等于成功。

## 仓库结构

```text
.
├── app.py / agent_server.py       # Agent Server 与 HTTP 入口
├── action_service.py              # 统一业务编排层
├── director_agent.py              # veADK 导演 Agent
├── domain_models.py               # Brief、Shot、ProjectState 等模型
├── project_store.py               # 本地/TOS 状态持久化和并发控制
├── storyboard_*.py                # 故事板生成、审核与重生成
├── video_*.py                     # 视频任务和 Sandbox 归档
├── assembly_workflow.py           # 最终拼接状态机
├── sandbox_media_worker.py        # 在 CodeEnv 中执行的媒体 Worker
├── project_manifest.py            # Manifest、报告和交付信息
├── knowledge/                     # 中英文镜头语言、连续性和安全规则
├── evals/                         # 固定评测集、Code/LLM 评估器与采集脚本
├── tests/                         # Runtime 单元与契约测试
├── web/                           # React UI、Node BFF 和 veFaaS 构建
└── docs/                          # 架构、部署、媒体、排障和发布说明
```

## 本地快速开始

### 1. 前置条件

- Python 3.12；
- [uv](https://docs.astral.sh/uv/)；
- Node.js 20.19–22；
- 一个可用的火山方舟文本模型 API Key。

完整媒体链路还需要图片/视频模型权限、私有 TOS Bucket 和 AgentKit
CodeEnv Sandbox。缺少这些资源时仍可运行结构化方案生成和大部分测试。

### 2. 启动 Runtime

```bash
git clone <your-fork-or-repository-url>
cd cineagent
cp .env.example .env
# 只在本地 .env 中填写凭据；不要提交它

uv sync --native-tls
uv run pytest -q
uv run python app.py
```

另一个终端执行：

```bash
curl -sS http://127.0.0.1:8000/health
curl -sS http://127.0.0.1:8000/list-apps

curl -sS \
  -X POST http://127.0.0.1:8000/actions/invoke \
  -H 'Content-Type: application/json' \
  -H 'user_id: local_user' \
  -H 'session_id: local-list-projects' \
  --data '{"action":"list_projects","limit":20}'
```

`/list-apps` 返回的名称是部署协议标识，客户端应读取它，而不是硬编码。

### 3. 启动 Web

```bash
cp web/.env.example web/.env.local
# 填写本地 Runtime、Session Secret 和 OIDC 配置

cd web
npm ci
npm run check
npm run dev
```

访问 `http://localhost:8000`。Web 的 Node 服务同时提供 React 静态资源和
`/api/*` BFF；浏览器不会直接获得 Runtime API Key、TOS 凭据或 OIDC
Client Secret。具体配置见 [Web 说明](web/README.md)。

## 云端部署概览

1. 从 `agentkit.example.yaml` 创建本地、受忽略的 `agentkit.yaml`；
2. 配置模型、Knowledge、Mem0、TOS、Sandbox 和 Runtime 托管变量；
3. 使用 AgentKit CLI 构建并发布 Runtime；
4. 构建 Web 的 veFaaS 代码包，配置 UserPool OIDC 与 BFF 环境变量；
5. 通过 API Gateway 暴露 Web，并关闭路由级自定义超时；
6. 完成不付费冒烟测试，再逐次确认费用执行真实 E2E。

完整步骤、回滚和验收清单见 [部署指南](docs/deployment.md)。

## 测试与评测

```bash
# Runtime
uv run pytest -q

# Web
cd web
npm ci
npm run check
npm run test:e2e

# DirectorPlan 固定评测集
cd ..
uv run python -m evals.scripts.validate_dataset
```

单元测试验证代码契约，AgentKit 离线/在线评测验证模型质量，真实 E2E
验证模型、TOS、Sandbox 和云端配置能否共同完成交付。三者不能互相替代。
评测设计见 [evals/README.md](evals/README.md)。

## 安全与公开仓库约定

- `.env`、`agentkit.yaml`、真实部署记录、云资源 ID 和生成媒体均不入库；
- Runtime、Web 和 Sandbox 仅使用最小权限角色；
- 项目读取和下载必须先验证所有者；
- 预签名 URL 不写入项目摘要、日志或 Local Storage；
- 故事板未全部批准时禁止生成视频；
- 图片、视频和 Sandbox 操作必须逐次确认费用；
- 真人素材必须具备有效肖像和使用授权。

漏洞报告方式见 [SECURITY.md](SECURITY.md)，公开发布检查见
[Public Repo 指南](docs/public-release.md)。

## 文档导航

- [架构与关键概念](docs/architecture.md)
- [部署与回滚](docs/deployment.md)
- [媒体流水线](docs/media-pipeline.md)
- [常见问题与排障](docs/troubleshooting.md)
- [资源清理](docs/cleanup.md)
- [Public Repo 发布指南](docs/public-release.md)
- [Web UI 与 BFF](web/README.md)
- [评测体系](evals/README.md)
- [部署记录模板](docs/deployment-record.example.md)
- [E2E 验收模板](docs/e2e-validation.example.md)
- [贡献指南](CONTRIBUTING.md)

## 许可证

本仓库当前尚未包含开源许可证。正式公开前，仓库所有者需要选择并添加
`LICENSE`；在此之前，不应假定源码已经获得开源使用、修改或再分发授权。

## 进一步阅读

- [AgentKit 文档](https://docs.volcengine.com/docs/86681?lang=zh)
- [veADK 文档](https://volcengine.github.io/veadk-python/cn/docs/framework/)
