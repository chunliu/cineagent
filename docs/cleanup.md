# CineAgent 云资源清理

资源清理是破坏性操作，与版本回滚不同。执行前先从本地私有部署记录解析
准确目标，并以只读方式核对所有权、关联关系和需要保留的项目。

## 资源分类

通常由本部署独占：

- AgentKit Runtime、镜像仓库和构建流水线；
- veFaaS Web Application、函数 Revision；
- 专用 API Gateway 服务、路由和 Upstream；
- Agent Server Session 数据库或 Schema；
- CineAgent 项目对象 Prefix；
- 项目级 Sandbox Sessions。

可能被多个应用共享，默认不得删除：

- AgentKit Knowledge；
- Mem0；
- CodeEnv Sandbox Tool；
- 私有 TOS Bucket 本身；
- UserPool 和企业身份源；
- IAM Role。

“CineAgent 使用该资源”不能证明“CineAgent 独占该资源”。

## 清理顺序

1. 停止 Web 新请求；
2. 等待或记录运行中的视频和 Sandbox 任务；
3. 导出需要保留的 Manifest、最终 MP4 和审计信息；
4. 将 API Gateway 流量摘除；
5. 删除 veFaaS Web 和 AgentKit Runtime；
6. 删除独占的 Session 数据库；
7. 清理项目级 Sandbox Sessions；
8. 仅在获得明确批准后删除项目对象 Prefix；
9. 对所有目标执行最终只读查询。

删除 TOS 对象和数据库通常不可恢复。不要对 Bucket 根路径、工作区根路径或
未解析变量执行递归删除。

## 清理记录

至少记录：

- 操作者、时间、环境和 Git commit；
- 删除与保留的资源列表；
- 运行中任务的处置；
- 备份位置和恢复方式；
- 删除后的只读验证结果。
