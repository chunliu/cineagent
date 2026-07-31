# CineAgent 排障指南

排障时先确定错误发生在哪一层：

```text
Browser -> API Gateway -> veFaaS BFF -> AgentKit Runtime
                                      -> Ark / TOS / Sandbox / Memory
```

记录 HTTP 状态、Action、`project_id`、BFF request ID、Runtime session ID
和发生时间；不要复制 API Key、Cookie、预签名 URL 或模型临时 URL。

## Web 返回 504 Gateway Timeout

优先读取 API Gateway 路由配置。CineAgent Web 要求关闭路由级自定义超时：

```text
AdvancedSetting.TimeoutSetting.Enable=false
```

如果误设为 0.3 秒，即使函数超时是 300 秒，`/api/agent/action` 仍会快速
504。每次部署或更新路由后都应重新读取验证。随后再检查：

1. veFaaS 函数 Request Timeout；
2. BFF 到 Runtime 的客户端超时；
3. Runtime Trace 是否收到请求；
4. OIDC Token/JWKS 请求是否卡住。

## 页面提示当前阶段不允许该操作

这通常不是权限故障，而是 UI 使用了过期项目状态，或外部异步任务刚完成。

1. 调用 `get_project`；
2. 读取最新 `allowed_actions`；
3. 确认单个视频、归档或拼接任务状态；
4. 仅在目标 Action 出现后启用按钮。

409 时重新读取项目，不要对写 Action 自动重试。前端不能只根据顶部步骤条
或 `stage` 推测操作权限。

## veADK Studio 显示 Runtime 不支持

依次检查：

1. `GET /list-apps` 是否返回应用名；
2. `/apps/{app_name}/app-info`、Session 和 `/run_sse` 是否存在；
3. Runtime 入口是否为 `python -m app`；
4. `agentkit.yaml` 的 `entry_point` 是否为 `app.py`；
5. 控制台是否仍显示旧镜像。

只提供自定义 `/invoke` 的简单 HTTP 服务不足以连接 Studio；必须运行标准
`AgentkitAgentServerApp`。

## `/actions/invoke` 返回 404

确认请求没有发到 Agent Server 的流式 `/invoke`。自定义 Action 路由必须
在 A2A 根 Mount 之前注册。运行 Runtime 契约测试定位路由回归：

```bash
uv run pytest -q tests/test_agent_server_app.py tests/test_runtime_actions.py
```

## UserPool 登录成功但回调超时

登录页面成功不代表 BFF 已完成回调。检查：

- `CINEAGENT_PUBLIC_BASE_URL` 与登记的 Redirect URI 完全一致；
- Token Endpoint、Discovery 和 JWKS 可从 veFaaS 访问；
- Client ID/Secret 与 UserPool 匹配；
- OIDC HTTP 超时未高于网关允许时间；
- API Gateway 路由级自定义超时已关闭；
- veFaaS Revision 已包含最新环境变量。

不要把授权码、Token 或 Client Secret放入工单和日志。

## 根页面返回“前端构建产物不存在”

veFaaS 代码包缺少 React `dist/`。重新执行：

```bash
cd web
npm ci
npm run build:vefaas
```

确认 `.vefaas-output` 同时包含 Server 和静态构建产物，再发布新 Revision。
不要直接上传未执行构建的源码目录。

## 项目列表返回 500

检查 Runtime 是否具备 TOS 数据面权限：

- 优先确认 Runtime IAM Role；
- 或确认 `TOS_ACCESS_KEY` 与 `TOS_SECRET_KEY` 成对配置；
- Bucket、Region、Endpoint 和项目 Prefix 必须一致。

只检查环境变量名称，不在日志中打印值。角色“已关联”不等于已获得 Bucket
数据面权限。

## Tool 没有要求费用确认

- Agent Server Tool：付费 Action 必须注册在确认映射中，并调用
  `ToolContext.request_confirmation`；
- Web Action API：由页面确认框产生本次请求的 `confirm_cost=true` 或
  `confirm_sandbox_cost=true`，不会出现 ADK Confirmation Event；
- 恢复执行时参数变化必须返回 `CONFIRMATION_MISMATCH`。

## Agent Session 重启后丢失

未配置 `CINEAGENT_SESSION_DB_URL` 时使用进程内 SessionStore，重启或扩容
会丢失对话。ProjectState 保存在 TOS，因此项目进度不应丢失。

多副本环境应配置独立 PostgreSQL/MySQL 数据库，并重新发布 Runtime。

## 在线评测输出多了说明文字

评测输入必须是 JSON，且 `action` 精确等于 `evaluate_director_plan`。
Runtime 前置回调会直接返回结构化方案。自然语言请求“请评测”会走普通
对话路径，输出不保证是纯 JSON。

## DirectorPlan 缺少 Shot 字段

生成器允许一次有界结构修复重试。第二次仍缺 `scene_description` 等必填
字段时应返回 422，不能写入项目或评测集。检查 DirectorPlan Schema、模型
输出长度和 Runtime 镜像是否包含最新修复逻辑。

## Sandbox 任务 unknown 或结果无效

- `unknown`：先查询原任务，禁止立即重复收费提交；
- 任务不存在：只恢复 TOS 中唯一、完整且哈希可验证的产物；
- 多个候选：停止并人工确认，不能猜测；
- 0 字节：检查是否错误读取了 TOS FUSE 目标路径的瞬时 `stat`；
- 哈希不一致：标记失败并保留证据，不写入成功状态。

更多媒体状态见 [媒体流水线](media-pipeline.md)。

## 凭据意外写入配置

1. 立即停止发布或推送；
2. 将凭据从工作区、构建包和日志中移除；
3. 检查 Git 历史，而不只是当前 diff；
4. 已提交或外泄的凭据立即轮换；
5. 重新执行公开发布检查。
