# CineAgent 媒体流水线

本文解释故事板、视频、TOS、Sandbox 和 FFmpeg 如何协作。重点是异步状态、
大文件边界和可恢复性。

## 职责边界

方舟视频模型返回异步任务和短期结果 URL。CineAgent 不在 Runtime 中下载
或处理大型媒体：

| 组件 | 职责 |
|---|---|
| Runtime | 审核/费用门禁、任务编排、ProjectState、小型 Job JSON |
| 方舟 | 图片生成和异步视频生成 |
| Sandbox | 下载、FFprobe、哈希、归档、FFmpeg 拼接 |
| TOS | 项目状态和持久媒体的事实来源 |
| Web | 展示状态和预览，不持久化临时 URL |

FFmpeg/FFprobe 只需要安装在 Sandbox，不需要放入 Runtime 镜像。

## 项目级 TOS Mount

所有项目可以共用一个 CodeEnv Tool，但每个项目使用独立 Sandbox Session，
且只挂载自己的对象 Prefix：

```text
Session ID: <media-session-prefix>-<project-id>
BucketPath: /<project-root>/<project-id>/
LocalMountPath: /home/gem/workspace
```

Runtime 在提交命令前显式创建或校验 Mount。不能依赖异步命令隐式创建
Session，因为隐式会话可能没有 TOS Mount。

挂载目录：

```text
/home/gem/workspace/
├── archive-jobs/
├── clips/
├── last-frames/
├── worker/
├── final/
└── reports/
```

## 1. 故事板生成与审核

`generate_storyboards` 为三个 Shot 调用图片模型。它是付费操作，必须确认。
图片写入 TOS 后，项目进入 `storyboards_ready`。

每个 Shot 都有独立审核结果：

- `approved`：保留当前故事板；
- `rejected`：保存审核理由；
- `regenerate`：将原 Prompt 与审核理由共同用于重生成；
- 只有三张全部批准后，项目才进入 `storyboards_approved`。

## 2. 异步视频任务

按 `shot_1 → shot_2 → shot_3` 调用 `submit_video_task`。提交会产生模型
费用，必须逐次确认。

任务状态：

```text
queued -> running -> succeeded
                  \-> failed
```

使用 `refresh_video_task` 查询。只有状态为 `succeeded`，且视频 URL 和
尾帧 URL 均存在，才允许归档。前端轮询超时只表示“停止自动查询”，不能把
远端任务改为失败。

## 3. 提交 Sandbox 归档

Action 示例：

```json
{
  "action": "archive_video_artifacts",
  "project_id": "cine_example_01",
  "shot_id": "shot_1",
  "confirm_sandbox_cost": true
}
```

Runtime 会：

1. 把模型结果 URL 写入私有 TOS 的短期 `archive-jobs/*.json`；
2. 发布内容寻址的 Sandbox Worker；
3. 创建或校验项目级 TOS Mount；
4. 提交异步 Sandbox 命令。

短期 URL 不进入命令行、项目摘要、Manifest 或结构化日志。

## 4. Sandbox 下载、校验和归档

Worker 检查：

- URL 必须使用 HTTPS；
- 视频不超过 500 MiB，尾帧不超过 30 MiB；
- 视频可被 FFprobe 解析，画幅约为 16:9；
- 时长与 Shot 定义偏差不超过 2 秒；
- 尾帧为 JPEG、PNG 或 WebP；
- 尾帧画幅与视频一致，且不低于 512×288；
- 输出非空，并计算 SHA-256。

内容寻址的输出：

```text
clips/shot_<n>-<sha256-prefix>.mp4
last-frames/shot_<n>-<sha256-prefix>.<ext>
```

文件大小必须取自已经完成下载、FFprobe 和 SHA-256 的本地临时文件。
TOS FUSE 在 `copyfile` 返回后可能短暂报告 0 字节，不能立即依赖目标路径
的 `stat` 写入 ProjectState。

Worker 无论成功或失败，都应删除包含短期 URL 的 Job 文件。

## 5. 刷新归档状态

`refresh_video_artifacts` 查询 Sandbox 结果，然后通过 TOS HEAD 重新验证
对象大小和哈希。ProjectState 只保存安全的 `tos_uri`、SHA-256、大小和
Content-Type，不保存媒体字节或临时 URL。

| 状态 | 处理 |
|---|---|
| `queued` / `running` | 继续刷新，禁止重复提交 |
| `unknown` | 先查询原任务，不立即重提 |
| 任务明确不存在 | 尝试从 TOS 恢复唯一有效产物，否则标记失败 |
| `failed` | 修复原因并重新确认费用后重试 |
| `succeeded` | 视频和尾帧引用都验证成功后完成 |

Sandbox 返回无效 JSON、错误哈希、0 字节元数据或不可验证对象时，Runtime
返回可解释错误，而不是宣称成功。

## 6. 自动剪辑

三段都归档后，项目进入 `videos_ready`。`submit_assembly` 经费用确认后，
让 Sandbox 从挂载的 `clips/` 读取片段，统一编码并生成：

```text
final/<project-id>-<sha256-prefix>.mp4
final/<project-id>-<sha256-prefix>.json
```

`refresh_assembly` 查询状态。若异步任务元数据丢失，但 TOS 中恰好存在
一组可验证且唯一的最终 MP4 与 Manifest，Runtime 可以恢复结果；存在多个
候选或校验不一致时必须停止并要求人工处理。

成功后项目进入 `assembled`，再生成项目报告和临时下载授权。

## 验收清单

- [ ] Runtime 镜像中不需要 FFmpeg
- [ ] Runtime 关联正确的 Sandbox Tool
- [ ] 一个项目只挂载自己的 TOS Prefix
- [ ] 未批准故事板不能生成视频
- [ ] 未确认费用不能生成图片/视频或使用 Sandbox
- [ ] 三段视频和尾帧都有大小、SHA-256 和 TOS 引用
- [ ] `archive-jobs/` 没有遗留临时 URL
- [ ] FUSE 瞬时 0 字节不会污染 ProjectState
- [ ] 异步任务丢失时只恢复唯一、完整、可验证的产物
- [ ] Sandbox 失败时 Agent 不会声称成功
