# 同研 W7 · AI 对照评测

第一版评测集包含 10 个自编合成项目、10 篇自编经验文章、30 条推荐查询和 20 条有明确出处的问答。推荐查询包含技能完全匹配、技能部分匹配、按兴趣探索和时间不足的场景。问答每题绑定一个应能在经验原文核对的事实。 [固定题集](../scripts/ai_evaluation_cases.py)

## 采集结果

在仓库根目录运行脚本。Python 环境安装 `backend/requirements.lock` 和 `httpx`。将 `DATABASE_URL` 指向一个空的、独立的 `tongyan_validation_*` PostgreSQL 数据库。脚本会运行迁移，并通过现有接口发布合成项目与文章。每次采集使用新的空数据库及未使用过的输出目录。

```powershell
python scripts/evaluate_ai.py collect --output dist/ai-evaluation/run-1
```

默认采集规则推荐和关键词检索结果。配置 `DASHSCOPE_API_KEY` 并确认 PostgreSQL 支持 pgvector 后，可加 `--model` 在同一批数据和相同输入下补采语义推荐与经验问答。此模式会发出真实百炼请求，并尝试先索引 10 篇合成文章。问答实际检索的索引覆盖与索引请求量记录在 `run.json`。建议保留维度、权重、模型和代码版本记录以便复现。

`run.json` 记录每道题的候选、序号、调用量、响应时长、错误和夹具命中。延迟来自进程内 HTTP 评测，P50 和 P95 分别使用最近秩分位数。夹具命中统计用于复核采集过程。

## 独立评审

把同一份 `review-template.json` 分别交给两名评审。每人填写各自的 `reviewer`，并把每项的 `accepted` 填为 `true` 或 `false`。模板内隐藏生成方式。评审依据如下。

- 推荐候选的实际岗位、技能和投入与题目目标相关时，标记为认可。
- 问答摘录确实支持该题给出的关键事实，而且出处和版本对应时，标记为认可。

评审结束后将两份文件汇总。前 3 条推荐认可率使用两人均认可的条目数除以实际展示的条目数。关键事实引用正确率使用至少有一项引用获两人共同认可的题数除以全部问答题数。无结果和错误继续单列，分歧保留对应的评审条目编号。

```powershell
python scripts/evaluate_ai.py grade --run dist/ai-evaluation/run-1/run.json --review reviewer-a.json reviewer-b.json --output dist/ai-evaluation/run-1/comparison.json
```

本评测记录 API 返回质量、延迟和调用量。项目查找用时、草稿修改量和五人试用走查用团队任务单另行采集，权限与业务验收依照测试报告记录。 [试用任务单](同研五人试用任务单.md)
