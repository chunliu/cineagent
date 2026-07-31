# CineAgent v2 资源清理

清理 v2 前先记录 Runtime ID、veFaaS 函数 revision（当前稳定版本见本地
受忽略的 `deployment-record.md`）、APIG
路由和需要保留的项目。
不要删除 v1 或共享资源。

v2 专属资源：

- v2 Runtime、Pipeline、CR Repository；
- v2 veFaaS Web Application、函数和专用 APIG 服务/路由/Upstream；
- v2 Session 数据库/Schema；
- `tos://<your-private-tos-bucket>/cineagentv2/projects/`；
- `cineagentv2-media-*` Sandbox Sessions。

默认共享且不得随 v2 清理：

- Knowledge `cineagent_film_knowledge`；
- Mem0；
- 项目配置中关联的共享 CodeEnv Tool；
- 项目配置中关联的私有 TOS Bucket；
- v1 Runtime、Web 和 `cineagent/projects/`。

顺序：

1. 停止 v2 Web 新请求；
2. 等待或记录运行中的视频/Sandbox 任务；
3. 导出需要保留的 v2 Manifest；
4. 删除 v2 Runtime、veFaaS Web 应用及专用 APIG 路由；
5. 删除 v2 SessionStore；
6. 仅在明确批准后删除 v2 TOS Prefix 和 v2 Sandbox Sessions。

删除对象数据属于不可恢复操作，必须先做只读清单和所有权复核。
