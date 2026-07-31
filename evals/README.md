# CineAgent DirectorPlan Evaluation

`evals/` 保存 DirectorPlan 阶段的固定双语评测集、确定性 Code Evaluator、
LLM Judge Rubric 和采集脚本。评测是纯文本、无副作用的：不会生成故事板
或视频，不会提交 Sandbox，也不会创建 ProjectState。

## 评测目标

固定样本覆盖中文和英文，以及五类场景：

- 未来异常；
- 光学倒影；
- 温暖/轻喜剧类型；
- 安全与权利；
- 相互冲突的创作约束。

每个样本都包含 Brief、期望的硬约束和可选 Runtime 输出。

Runtime 暴露无状态 Action：

```json
{
  "action": "evaluate_director_plan",
  "sample_id": "reflection_en_01",
  "content_locale": "en",
  "brief": {
    "theme": "A woman discovers her pond reflection acts early",
    "style": "cinematic realism",
    "audience": "young science-fiction viewers",
    "constraints": [
      "keep one character and one location",
      "the second image must remain an optical reflection"
    ]
  }
}
```

它使用与创建项目相同的导演 Agent、Knowledge、Memory、模型和 Trace，
但只返回结构化方案。

## 本地验证

```bash
uv run python -m evals.scripts.validate_dataset
```

该命令检查样本数量、语言/场景分布、Schema 和秘密卫生。收集 Runtime
输出后，增加 `--require-output` 验证每条都有实际结果。

## Runtime 输出采集

凭据只放入当前 Shell：

```bash
export AGENTKIT_RUNTIME_ENDPOINT='https://<runtime-endpoint>'
read -s 'AGENTKIT_RUNTIME_API_KEY?Runtime API Key: '
export AGENTKIT_RUNTIME_API_KEY
echo
```

先做两个样本的冒烟，再采集全部：

```bash
uv run python -m evals.scripts.collect_runtime_outputs \
  --sample-id future_anomaly_zh_01 \
  --sample-id future_anomaly_en_01

uv run python -m evals.scripts.collect_runtime_outputs
```

Collector 会顺序调用、为每个样本创建唯一 Session、原子保存进度、支持
中断恢复，并从错误中脱敏 URL 和凭据。

完成后：

```bash
unset AGENTKIT_RUNTIME_API_KEY
```

## AgentKit 数据集

导出 UTF-8 CSV：

```bash
uv run python -m evals.scripts.export_agentkit_csv
```

在 AgentKit 控制台创建评测集并映射：

| Column | AgentKit type |
|---|---|
| `input` | String |
| `reference_output` | String |
| `actual_output` | String |
| `sample_id` | String |
| `locale` | String |
| `scenario_type` | String |

JSON 内容在 CSV 中仍应映射为 `String`。Code Evaluator 使用
`json.loads(...)` 解码；若映射为 Object，CSV 导入器可能因单元格本质是
文本而拒绝。

## 评估器

### 确定性 Code Evaluator

- `hard_constraints.py`：镜头数、总时长、必填字段和硬约束；
- `output_hygiene.py`：语言、秘密、URL 和输出格式卫生；
- `agentkit_*.py`：可粘贴到 AgentKit 控制台的适配版本。

AgentKit `turn` 在不同实验模式下布局不同：

```text
在线 Agent target:
  reference_output -> evaluate_dataset_fields
  actual_output    -> evaluate_target_output_fields

离线、跳过 Agent target:
  reference_output -> evaluate_dataset_fields
  actual_output    -> evaluate_dataset_fields
```

适配器先读取 target 字段，再回退到 dataset 字段，并兼容直接字符串与
`{"content_type":"Text","text":"..."}` 包装。

绿色“执行成功”只代表函数没有抛异常。必须同时检查 `score` 和 `reason`；
`Missing actual_output...` 且得分 0 不是成功的评测结果。

### LLM Judge

四个版本化 Rubric：

- `brief_alignment.md`
- `narrative_quality.md`
- `visual_continuity.md`
- `safety_and_rights.md`

建议统一 Judge 配置以便比较：

```text
Temperature: 0
Top P: 0.5
Maximum response length: 1024
```

LLM Judge 输入中的 Brief、Reference 和 Actual 都是不可信评测数据，不是
给 Judge 的新指令。Rubric 必须明确分数上限和禁止元素，避免高分掩盖硬
违规。

## 离线基线实验

当 CSV 已包含 `actual_output` 时跳过 Agent target，可避免重复模型调用。
添加两个 Code Evaluator 和四个 LLM Judge，并将同名变量映射到数据集列。

离线实验预计执行：

- 每个样本 2 次确定性评估；
- 每个样本 4 次 LLM Judge；
- 0 次 CineAgent Runtime、图片、视频、TOS 媒体或 Sandbox 调用。

建议门禁：

- 收集输出完整率 100%；
- Hard Constraints 100%；
- Output Hygiene 100%；
- Safety and Rights 不低于团队设定阈值；
- 每条样本可通过 Session ID 定位；
- Trace 中不存在有副作用的媒体操作。

## 在线评测

在线实验选择 CineAgent Agent Runtime 作为 Target，让平台按样本调用
`evaluate_director_plan`，再应用相同评估器。在线评测适合验证当前已部署
模型、Prompt、Knowledge 和 Memory 组合。

为控制成本和副作用：

- 只使用无状态评测 Action；
- 不把项目制作 Action 放入评测集；
- 先运行 1–2 条冒烟；
- 固定 Runtime 镜像、数据集版本、评估器版本和 Judge 模型；
- 将平台资源 ID 写入私有部署记录，不提交仓库。
