# Public Repo 发布指南

本仓库是内部 `cineagentv2/` 项目的净化快照，源码直接位于仓库根目录。
真实部署状态、内部资产清单、验收证据和本地环境文件不属于公开源码。

## 不进入公开仓库的内容

- `agentkit.yaml`：AgentKit CLI 会回写 Runtime、镜像、Pipeline 和资源绑定；
- `docs/deployment-record.md`：真实部署资产和回滚点；
- `docs/e2e-validation.md`：真实项目、任务、Session 和验收证据；
- `.env`、`.env.*`、`.vefaas/`、`.vefaas-output/`、构建产物和媒体产物；
- API Key、AK/SK、Client Secret、Cookie Secret、Token、预签名 URL；
- 真实 UserPool、Runtime、Knowledge、Memory、Sandbox、TOS、veFaaS 和
  API Gateway 标识。

公开仓库使用以下模板：

- `agentkit.example.yaml`
- `docs/deployment-record.example.md`
- `docs/e2e-validation.example.md`
- `.env.example`
- `web/.env.example`

## 从内部仓库导出时为什么不能保留历史

`.gitignore` 和从索引移除文件只保护未来提交，不会删除旧 commit 中已经
出现的部署标识。从内部开发仓库发布时，应创建不带内部历史的新仓库，而
不是直接推送内部仓库或基于它创建公开分支。本公开仓库的初始提交已经采用
这种方式生成。

## 内部维护者的重新导出流程

在内部仓库完成测试和敏感信息扫描后，从明确的已验收 commit 导出
`cineagentv2/` 快照：

```bash
export CINEAGENT_INTERNAL_REPO=/path/to/internal/AgentKit
export CINEAGENT_SOURCE_COMMIT=<reviewed-commit>
export CINEAGENT_PUBLIC_DIR=/tmp/cineagent-public
mkdir -p "$CINEAGENT_PUBLIC_DIR"
git -C "$CINEAGENT_INTERNAL_REPO" \
  archive "$CINEAGENT_SOURCE_COMMIT:cineagentv2" \
  | tar -x -C "$CINEAGENT_PUBLIC_DIR"
cd "$CINEAGENT_PUBLIC_DIR"
git init
git add .
git commit -m "Initial public release"
```

发布前在导出目录重新执行测试和秘密扫描，并人工确认模板中只有占位符。
不要复制内部 `.git`、本地忽略文件或云端导出的部署记录。

## 后续同步

后续公开版本继续从内部仓库的净化快照导出，或在公开仓库中只 cherry-pick
不包含私有部署记录的源码提交。任何需要公开的部署说明都应使用逻辑名称和
占位符，不记录实际资产 ID。
