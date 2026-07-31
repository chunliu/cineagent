# CineAgent 视频产物与 Sandbox 媒体流程

## 目标与职责边界

方舟视频模型返回的是异步任务和短期结果 URL。CineAgent 不在 AgentKit
Runtime 中下载、校验或上传视频，而是把这些工作交给绑定的 CodeEnv
Sandbox：

- Runtime：编排、费用门禁、小型 job 与 ProjectState 读写；
- Sandbox：下载视频和尾帧、FFprobe 校验、计算哈希、写入 TOS；
- TOS：项目状态和所有持久媒体的事实来源；
- FFmpeg/FFprobe：只安装在 Sandbox，不安装在 Runtime 镜像。

## 项目级 TOS Mount

所有项目共用同一个 Sandbox Tool，但每个项目使用独立 Session：

```text
Session ID: cineagentv2-media-<project-id>-tos-v1
BucketPath: /cineagentv2/projects/<project_id>/
LocalMountPath: /home/gem/workspace
```

Runtime 在提交异步命令前调用 Session API，显式创建或校验以上挂载。
不能依赖 `AsyncExecCommand` 隐式创建 Session，因为隐式会话可能没有
TOS Mount。

挂载后的目录结构：

```text
/home/gem/workspace/
├── archive-jobs/
├── clips/
├── last-frames/
├── worker/
├── final/
└── reports/
```

## Step 1：提交视频生成任务

故事板全部批准后，按 `shot_1 → shot_2 → shot_3` 顺序调用
`submit_video_task`。该 Action 会产生视频模型费用，必须传入
`confirm_cost: true`。

视频任务返回 `queued` 或 `running` 时调用 `refresh_video_task`。只有
状态为 `succeeded` 且视频 URL、尾帧 URL 均存在时，才允许归档。

## Step 2：提交 Sandbox 归档

```bash
uv run agentkit invoke run \
  --runtime-id <RUNTIME_ID> \
  --region cn-beijing \
  --payload '{
    "action": "archive_video_artifacts",
    "project_id": "cine_example_01",
    "shot_id": "shot_1",
    "confirm_sandbox_cost": true
  }' \
  --headers '{
    "user_id": "learning_user",
    "session_id": "cine-example-archive-shot-1"
  }'
```

Runtime 会：

1. 将模型结果 URL 写入私有 TOS 的短期 `archive-jobs/*.json`；
2. 发布内容寻址的 Sandbox Worker；
3. 创建或校验项目级 TOS Mount；
4. 提交异步 Sandbox 命令。

下载 URL 不进入 Sandbox 命令行、项目摘要、Manifest 或结构化日志。

## Step 3：Sandbox 下载与校验

Worker 对视频和尾帧执行以下检查：

- 下载地址必须是 HTTPS；
- 视频不超过 500 MiB，尾帧不超过 30 MiB；
- 视频可被 FFprobe 解析，画幅约为 16:9；
- 视频时长与 Shot 定义偏差不超过 2 秒；
- 尾帧为受支持的 JPEG、PNG 或 WebP；
- 尾帧与视频宽高比一致，且不低于 512×288；
- 输出文件非空，并计算 SHA-256。

通过后写入：

```text
clips/shot_<n>-<sha256前16位>.mp4
last-frames/shot_<n>-<sha256前16位>.<ext>
```

文件大小取自已经完成下载、FFprobe 和 SHA-256 的临时源文件。不要依赖
TOS FUSE 目标路径在 `copyfile` 返回后的瞬时 `stat`，因为挂载层可能
短暂报告 0 字节。

Worker 无论成功或失败都会尝试删除包含短期 URL 的 job 文件。

## Step 4：刷新归档任务

```bash
uv run agentkit invoke run \
  --runtime-id <RUNTIME_ID> \
  --region cn-beijing \
  --payload '{
    "action": "refresh_video_artifacts",
    "project_id": "cine_example_01",
    "shot_id": "shot_1"
  }' \
  --headers '{
    "user_id": "learning_user",
    "session_id": "cine-example-refresh-shot-1"
  }'
```

Runtime 查询 Sandbox 结果，重新通过 TOS HEAD 校验对象大小和哈希，再把
安全的 `tos_uri`、SHA-256、大小与 Content-Type 写入 ProjectState。
媒体字节不会回传 Runtime。

### 归档状态恢复

| 状态 | 处理 |
|---|---|
| `queued` / `running` | 继续 `refresh_video_artifacts`，禁止重复提交 |
| `unknown` | 先查询原任务；仍不能直接重提 |
| `unknown` 且任务明确不存在 | Runtime 转为 `failed`，允许安全重提 |
| `failed` | 修正原因并重新确认 Sandbox 费用后调用 `archive_video_artifacts` |
| `succeeded` | 必须同时存在视频和尾帧 TOS 引用后才算完成 |

Sandbox 返回无效 JSON、0 字节元数据、错误哈希或无法验证的 TOS 对象时，
Runtime 会将归档任务标记为 `SandboxArchiveInvalid`，而不是让任务一直
保持运行。Web UI 此时显示 `Retry archive`。

## Step 5：提交最终拼接

三个镜头均完成归档后，项目进入 `videos_ready`。调用
`submit_assembly`，并传入 `confirm_sandbox_cost: true`。Sandbox 从同一
项目挂载的 `clips/` 读取三个片段，标准化后生成最终 MP4：

```text
final/<project_id>-<sha256前16位>.mp4
final/<project_id>-<sha256前16位>.json
```

使用 `refresh_assembly` 查询结果。成功后项目进入 `assembled`。

## 验收清单

- Runtime 镜像中未安装 FFmpeg；
- Runtime 绑定了正确的 Sandbox Tool；
- Session ID 和项目 TOS Prefix 一一对应；
- Trace 中可以看到归档提交与刷新操作；
- 三段视频和三张尾帧均有 TOS 引用、大小和 SHA-256；
- `archive-jobs/` 没有遗留短期 URL；
- 未批准故事板不能生成视频；
- 未显式确认费用不能提交视频、归档或拼接；
- Sandbox 失败时 Agent 不会声称归档成功。
- 归档任务不存在或输出校验失败时会进入可解释、可人工重试的失败状态；
- TOS Mount 写入后的瞬时 0 字节不会污染最终 ProjectState。

完整真实链路验收结果见 [e2e-validation.md](e2e-validation.md)。
