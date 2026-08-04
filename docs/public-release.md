# Public Repo 发布指南

本仓库只应包含可复用源码、测试、公开知识内容和配置模板。真实部署状态、
内部资产清单、验收证据和本地环境不属于公开源码。

## 禁止进入仓库

- `agentkit.yaml`；
- `docs/deployment-record.md` 和 `docs/e2e-validation.md`；
- `.env`、`.env.*`、`.vefaas/`、`.vefaas-output/`；
- Runtime API Key、AK/SK、Client Secret、Cookie Secret 和 Token；
- 预签名 URL、模型临时 URL、个人信息；
- 真实 UserPool、Runtime、Knowledge、Memory、Sandbox、TOS、veFaaS、
  API Gateway ID 和私有镜像地址；
- 本地状态、日志、测试截图和生成媒体。

可公开的对应模板：

- `.env.example`
- `web/.env.example`
- `agentkit.example.yaml`
- `docs/deployment-record.example.md`
- `docs/e2e-validation.example.md`

## 每次发布前

```bash
uv run python scripts/security_baseline.py --include-history
uv run pytest -q

cd web
npm ci
npm run check
cd ..

git status --short
git diff --check
git ls-files \
  agentkit.yaml .env web/.env.local \
  docs/deployment-record.md docs/e2e-validation.md
```

最后一条命令应无输出。随后：

1. 对 Git 跟踪文件执行秘密扫描；
2. 检查依赖漏洞及其是否适用于当前执行路径；
3. 人工审阅完整 release diff；
4. 从干净 clone 重新构建；
5. 确认示例只包含逻辑名称和占位符；
6. 为发布打不可变 tag，并保留构建来源。

`scripts/security_baseline.py` 会以失败关闭方式检查：

- 私有部署文件是否意外进入 Git；
- 跟踪文件和 Git 历史中的高置信度凭据模式；
- AgentKit SDK 与 veADK 是否仍按已验收版本精确锁定；
- `pyproject.toml`、`requirements.txt` 和 `uv.lock` 是否一致。

扫描器只报告文件或 Commit 与问题类别，不回显命中的凭据值。它不能替代
凭据轮换、专用秘密扫描器或发布前人工审阅。

`npm run check` 会先执行生产依赖审计。唯一的自动例外是
`SECURITY.md` 已记录的 React Router RSC 专用公告；审计脚本会同时验证
项目没有 RSC 包、`use server` 或不稳定 RSC 入口。出现任何其他公告仍会
失败。

## Git 历史

`.gitignore` 只能保护未来提交。若秘密或内部部署数据曾进入任意 commit，
必须先轮换凭据，再使用专门工具清理历史并通知所有协作者重新 clone。
仅从当前索引删除文件不足以完成净化。

## 外部贡献

公开 Issue、PR 和测试日志也不能包含真实凭据、项目 ID、用户身份、临时
URL 或私有媒体。安全问题请按 [SECURITY.md](../SECURITY.md) 私下报告。
