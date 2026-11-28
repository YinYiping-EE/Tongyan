# 同研 W7 · AI 对照评测

第一版评测集包含 10 个自编合成项目、10 篇自编经验文章、30 条推荐查询和 20 条有明确出处的问答。推荐查询包含技能完全匹配、技能部分匹配、按兴趣探索和时间不足的场景。问答每题绑定一个应能在经验原文核对的事实。 [固定题集](../scripts/ai_evaluation_cases.py)

## 采集结果

在仓库根目录运行脚本。Python 环境安装 `backend/requirements.lock` 和 `httpx`。将 `DATABASE_URL` 指向一个空的、独立的 `tongyan_validation_*` PostgreSQL 数据库。脚本会运行迁移，并通过现有接口发布合成项目与文章。每次采集使用新的空数据库及未使用过的输出目录。

```powershell
python scripts/evaluate_ai.py collect --output dist/ai-evaluation/run-1
```

默认采集规则推荐和关键词检索结果。配置 `DASHSCOPE_API_KEY` 并确认 PostgreSQL 支持 pgvector 后，可加 `--model` 在同一批数据和相同输入下补采语义推荐与经验问答。此模式会发出真实百炼请求，并尝试先索引 10 个合成岗位和 10 篇合成文章。`run.json` 记录索引覆盖和索引请求量，可结合模型配置与代码版本复现评测。

`run.json` 记录每道题的候选、序号、调用量、响应时长、错误和夹具命中。延迟来自进程内 HTTP 评测，P50 和 P95 分别使用最近秩分位数。夹具命中统计用于复核采集过程。

模型组按实际执行结果统计。推荐区分语义排序、规则回退、预期为空和其他无结果，并逐条记录候选是否具有语义分数。问答区分返回引文、无结果和接口错误。`provider` 标记真实百炼调用和模拟演练的数据来源，评审模板继续隐藏生成方式。

候选 `e2a930a` 采集了当前合成题集的基线。推荐 30 条查询均成功，25 个有匹配目标的案例全部命中，5 个预期无结果的案例全部返回空。关键词问答 20 条均命中指定出处。两类查询都未调用百炼。真实模型结果及两名评审的评价在取得实际记录后汇总。

## 独立评审

把采集生成的 `review-template.csv` 分别交给两名评审。每人用 Excel 打开独立副本，在「评审人」列任意一行写姓名，在每行「认可」列填「是」或「否」，保存为 UTF-8 CSV 并保留条目编号。也可用 `review-template.json`，填写 `reviewer` 并将每项的 `accepted` 设为 `true` 或 `false`。两种格式均隐藏生成方式，评审依据相同。

- 推荐候选的实际岗位、技能和投入与题目目标相关时，标记为认可。
- 问答摘录确实支持该题给出的关键事实，而且出处和版本对应时，标记为认可。

评审结束后将两份文件汇总。前 3 条推荐认可率使用两人均认可的条目数除以实际展示的条目数。关键事实引用正确率使用至少有一项引用获两人共同认可的题数除以全部问答题数。无结果和错误继续单列，分歧保留对应的评审条目编号。

汇总保留模型组的整体认可率，同时分别给出实际语义排序和规则回退场次的认可率。可结合各场次的分母判断改进幅度。

```powershell
python scripts/evaluate_ai.py grade --run dist/ai-evaluation/run-1/run.json --review reviewer-a.csv reviewer-b.csv --output dist/ai-evaluation/run-1/comparison.json
```

## 页面试用记录

项目查找和草稿修改由试用者实际操作。用运行中的提交号生成记录表，示例使用 `64da495`。`observed` 表示真实试用，`synthetic` 表示合成演练。

```powershell
python scripts/record_ai_trial.py template --commit 64da495 --data observed --output dist/ai-trial-record.json
python scripts/record_ai_trial.py score --input dist/ai-trial-record.json --output dist/ai-trial-summary.json
```

试用成员 2 至 5 按表中顺序完成两次找项目。两次都要求岗位接收新手、每周最低投入不超过 4 小时，方向分别是软件与 Web（`web`）和人工智能（`ai`）。每个方向各有两次使用规则排序、两次使用 AI 辅助。准备固定项目数据后，参与者从打开匹配页开始计时，在详情中核对岗位达到要求时结束。分别填写带时区的 `started_at` 和 `ended_at`。未找到或中止时记录停止时间，并填写原因。

找到符合条件的岗位时，按当时的详情填写 `candidate` 的项目与岗位编号、方向、新手条件、最低投入、余量、招募状态、截止时间及试用者是否已申请或入队。用 `found`、`not_found`、`stopped` 记录结果。如果选中的岗位不符合条件，记录为 `not_found` 并写明原因。AI 辅助场次填写 `ai_ranking`，可记录为已显示 AI 排序（`shown`）、回退规则排序（`fallback`）或尚未进入结果页（`not_reached`）。汇总提供每组尝试与找到的人次、中止和未找到人次，以及成功场次的用时中位数。

项目负责人分别记录一份招募需求草稿和一批任务草稿。在 AI 预览后记录 `before`，在确认保存后记录 `after`。同一个岗位或任务在两份记录里用相同的字段编号。对新增或删除的字段，可在对应一侧留空。保存结果填 `saved`，中止填 `abandoned` 并写明原因。同一字段反复编辑只计一次，汇总只输出变化字段名和数量。若需先汇总部分场次，从输入中移除尚未执行的行，报告会列出未采集场次和草稿类型。

五人完整组队任务与权限验收继续使用原任务单。 [试用任务单](同研五人试用任务单.md)
