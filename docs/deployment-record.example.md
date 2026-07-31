# CineAgent v2 部署记录模板

> 复制为 `deployment-record.md` 后填写。实际记录已被 `.gitignore`
> 排除，不要把资源 ID、账号、Endpoint、镜像地址或凭据提交到公开仓库。

## 发布信息

- 日期：`YYYY-MM-DD`
- 操作者：`<operator>`
- Region：`<region>`
- Git commit：`<commit>`
- 测试结果：`<test summary>`

## AgentKit Runtime

- Runtime ID：`<runtime-id>`
- Runtime Name：`<runtime-name>`
- Runtime Image：`<private-image-reference>`
- Runtime Endpoint：`<runtime-endpoint>`
- Knowledge ID：`<knowledge-id>`
- Memory ID：`<memory-id>`
- Sandbox Tool ID：`<tool-id>`

## veFaaS Web

- Application ID：`<application-id>`
- Function ID：`<function-id>`
- Revision：`<revision>`
- API Gateway：`<gateway>`
- Endpoint：`<web-endpoint>`

## 冒烟测试

- [ ] Runtime `/health`
- [ ] Runtime `/list-apps`
- [ ] `/actions/invoke` 只返回当前用户项目
- [ ] Web `/api/health`
- [ ] UserPool OIDC 登录与退出
- [ ] Studio Session / SSE
- [ ] 日志中无凭据、预签名 URL 或模型临时 URL

## 回滚点

- 上一 Runtime 镜像：`<previous-image>`
- 上一 Web Revision：`<previous-revision>`
- 回滚验证：`<result>`
