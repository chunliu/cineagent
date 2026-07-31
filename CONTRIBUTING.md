# Contributing to CineAgent

感谢你改进 CineAgent。提交代码前，请先阅读架构和安全边界：

- [README](README.md)
- [架构说明](docs/architecture.md)
- [Security Policy](SECURITY.md)

## 开发环境

```bash
uv sync --native-tls
uv run pytest -q

cd web
npm ci
npm run check
npm run test:e2e
```

真实图片、视频和 Sandbox 操作可能产生费用。自动测试和普通 Pull Request
验证不得默认调用这些付费能力。

## 变更原则

- `ActionService` 是唯一业务事实来源，不在 Web 或 Agent Tool 中复制状态
  规则；
- 客户端只根据 `allowed_actions` 启用操作；
- 新增写 Action 时必须定义所有权、状态转换、幂等性和并发行为；
- 新增付费 Action 时必须同时实现 Agent Tool Confirmation 和 Web 逐次确认；
- 异步任务未完成时不得返回成功；
- 项目资产写入 ProjectState/TOS，不写入长期 Memory；
- 中英文行为变化需要同时更新 Prompt、测试和评测样本。

## Pull Request 检查

1. 保持变更聚焦，并说明用户可见行为；
2. 为新行为增加测试；
3. 更新受影响的 README 或 `docs/`；
4. 运行 Python、Web 和相关评测验证；
5. 执行 `git diff --check`；
6. 确认没有凭据、真实资源 ID、Endpoint、个人信息或生成媒体；
7. 对云端验证说明费用、Region、回滚和已清理的临时资源。

## 安全问题

不要在公开 Issue 或 Pull Request 中披露漏洞细节、凭据或私有部署信息。
请按 [SECURITY.md](SECURITY.md) 使用私有 GitHub Security Advisory。
