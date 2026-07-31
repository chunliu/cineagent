# CineAgent v2 排障

## Studio 显示 Runtime 不支持

依次检查：

1. `GET /list-apps` 是否返回 `["cineagentv2"]`；
2. `/apps/cineagentv2/app-info`、Session、`/run_sse` 是否存在；
3. Runtime 镜像入口是否为 `python -m app`；
4. `agentkit.yaml` 的 `entry_point` 是否为 `app.py`；
5. 控制台是否仍缓存了旧版本，必要时发布新镜像并刷新列表。

仅有 SimpleApp `/invoke` 不足以供 Studio 连接。

## `/actions/invoke` 返回 404

确认请求没有误发到标准流式 `/invoke`，并检查自定义路由是否排在 A2A
`/` Mount 之前。单元测试
`test_action_route_preserves_deterministic_contract` 会验证这一点。

## 项目列表在云端返回 500

先检查 Runtime 是否存在 TOS 数据面凭据：

- `TOS_ACCESS_KEY` 与 `TOS_SECRET_KEY` 必须成对出现；或
- `RUNTIME_IAM_ROLE_TRN` 对应角色具备目标 Bucket/Prefix 的最小权限。

不要在日志中打印环境变量值。可以通过 Runtime OpenAPI 只检查变量名称。
v2 首次发布曾只有角色关联、但角色未完成 TOS 数据面授权；补充 Runtime
托管 TOS 凭据后，`list_projects` 恢复为 200。

## 在线评测偶发缺少 Shot 字段

DirectorPlan 允许一次有界结构修复重试。若第二次仍缺
`scene_description` 等必填字段，应返回 422 并记录字段路径，不得把
不完整方案当作成功。检查当前镜像是否包含 `_generate_director_plan`
及对应回归测试。

## Tool 没有要求费用确认

付费 Action 必须位于 `PAID_ACTION_CONFIRMATION_FIELDS`。检查调用是否来自
Agent Server Tool；Web Action API 使用自己的布尔费用门禁，不会产生
ADK Confirmation Event。

确认恢复后如果参数变化，应返回 `CONFIRMATION_MISMATCH`，不能继续执行。

## Studio 会话重启后丢失

未设置 `CINEAGENT_SESSION_DB_URL` 时使用进程内 SessionStore，Runtime
重启或扩容会丢失对话。项目进度不会丢失，因为它保存在 TOS。

正式环境应为 v2 配置独立数据库 URL，并重新发布。

## 看到了 v1 项目或写入了 v1 Prefix

立即停止 v2 写操作，检查：

```text
project_store.py
tos_assets.py
assembly_workflow.py
video_archive_workflow.py
delivery.py
project_manifest.py
```

v2 路径必须以 `cineagentv2/projects/` 开头，Sandbox Session 必须以
`cineagentv2-media-` 开头。不要通过复制 v1 状态来“修复”。

## 在线评测输出多了说明文字

评测输入必须是 JSON 文本且 `action` 精确等于
`evaluate_director_plan`。这会触发根 Agent 前置回调并绕过协调模型。
若通过自然语言请求“请评测……”，则会走普通 Agent Tool 对话，输出不
保证是纯 JSON。

## Web 请求失败但 `/invoke` 可用

v2 BFF 必须调用 `/actions/invoke`，而不是 Agent Server 的 SSE
`/invoke`。检查 `web/server/runtime.js` 和部署环境的 Runtime Endpoint。

## 项目状态或 Sandbox 冲突

- 409：重新读取 `get_project`，以新的 `state_version` 和
  `allowed_actions` 决定下一步。
- Sandbox `unknown`：先刷新原任务，不立即重复收费提交。
- 归档对象：必须位于当前 v2 项目 Prefix，并通过大小和 SHA-256 校验。
- Session Mount：应为 `/cineagentv2/projects/<project_id>/`。

## 凭据处置

若 `agentkit launch` 将 Runtime API Key 写入 YAML：

1. 将 Key 保存到本地受忽略的环境文件或密码管理器；
2. 把 YAML 中的值恢复为空；
3. 检查 `git diff`、构建归档和日志；
4. 若已提交或外泄，立即轮换。
