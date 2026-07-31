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

## Git 历史

`.gitignore` 只能保护未来提交。若秘密或内部部署数据曾进入任意 commit，
必须先轮换凭据，再使用专门工具清理历史并通知所有协作者重新 clone。
仅从当前索引删除文件不足以完成净化。

## 外部贡献

公开 Issue、PR 和测试日志也不能包含真实凭据、项目 ID、用户身份、临时
URL 或私有媒体。安全问题请按 [SECURITY.md](../SECURITY.md) 私下报告。
