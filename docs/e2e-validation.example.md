# CineAgent v2 E2E 验收记录模板

> 复制为 `e2e-validation.md` 后填写。实际验收记录已被 `.gitignore`
> 排除，因为它可能包含项目 ID、Session ID、任务 ID、对象路径和云端
> Endpoint。

## 验收元数据

- 日期：`YYYY-MM-DD`
- Git commit：`<commit>`
- Runtime 版本：`<private deployment record reference>`
- Web 版本：`<private deployment record reference>`
- 测试用户：`<non-personal test identity>`
- 测试项目：`<project-id>`

## 验收清单

- [ ] UserPool 登录成功，用户隔离正确
- [ ] 创建中文项目并生成三镜头方案
- [ ] 创建英文项目并生成三镜头方案
- [ ] 生成三张故事板
- [ ] 驳回、按意见重新生成并批准
- [ ] 三个视频任务依次成功
- [ ] 三个视频及尾帧由 Sandbox 归档
- [ ] Sandbox FFmpeg 拼接成功
- [ ] 最终 MP4、Manifest 和评测可下载
- [ ] 页面刷新后项目状态可恢复
- [ ] Runtime Trace 可按 Session ID 定位
- [ ] Runtime、BFF 和浏览器日志无敏感值

## 结果

- 总体结论：`PASS | FAIL`
- 已知限制：`<limitations>`
- 失败与修复：`<failures and fixes>`
- 证据存放位置：`<private location>`
