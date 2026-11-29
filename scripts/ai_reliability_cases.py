"""SRS NFR07 scenarios and the pytest nodes that verify them."""

RULES = "tests/test_matching.py::test_rule_matching_reproducible_and_excludes_unavailable_roles"
SEMANTIC = "tests/test_matching.py::test_semantic_matching_reranks_only_eligible_roles"
KNOWLEDGE = "tests/test_content_moderation.py::test_knowledge_model_uses_verified_public_excerpts"
STREAM = "tests/test_content_moderation.py::test_knowledge_answer_stream_sends_only_verified_excerpts"
FACTS = "tests/test_w2.py::test_two_accounts_and_role_intersection"
OUTLINE = "tests/test_w2.py::test_ai_outline_does_not_write_or_invent_recruitment_terms"
COVERAGE = "tests/test_matching.py::test_coverage_uses_project_scoped_candidates_and_role_capacity"
EXPLANATION = "tests/test_matching.py::test_coverage_explanation_links_only_current_project_evidence"
TASKS = "tests/test_team_workspace.py::test_ai_task_drafts_recheck_members_and_require_confirmation"
BATCH = "tests/test_team_workspace.py::test_task_batch_is_atomic_and_retry_safe"
FALLBACK = "tests/test_ai_fallbacks.py::"

# Order by function and keep IDs stable when updating an assertion or test path.
CASES = {
    "REC": ("项目推荐", [
        ("同输入返回相同的排序、技能命中与缺口", RULES),
        ("过滤超过可投入时间和有经验门槛的岗位", RULES),
        ("排除截止、下架、满员及暂停项目", RULES),
        ("已有申请的项目退出个人推荐", RULES),
        ("游客预览须填写投入时间，限定方向后只返回相应项目", RULES),
        ("推荐中的准备资料只引用已发布并且未下架的文章", RULES),
        ("语义排序只返回真实且符合规则的项目与岗位", SEMANTIC),
        ("匿名或缺少 CSRF 令牌的语义请求被拒绝", SEMANTIC),
        ("模型运行期间暂停招募的项目从结果移除", SEMANTIC),
        ("向量服务读取超时后仍返回规则推荐", FALLBACK + "test_recommendation_keeps_rule_results_after_timeout"),
    ]),
    "QA": ("知识问答", [
        ("按明确输入的项目名称查询当前截止时间与岗位余量", FACTS),
        ("未公开项目信息及追问均无结果", FACTS),
        ("缺少可用模型时答疑返回空结果", KNOWLEDGE),
        ("匿名或缺少 CSRF 令牌的模型问答被拒绝", KNOWLEDGE),
        ("摘录对应已审核的文章、版本、原文和出处", KNOWLEDGE),
        ("模型请求隐藏原文中的联系方式", KNOWLEDGE),
        ("拒绝模型虚构的摘录", KNOWLEDGE),
        ("答复过程中下架的引用不再可见", KNOWLEDGE),
        ("流式输出与普通响应的来源和摘录一致，限流时仍可搜索", STREAM),
        ("超出问答预算后结束流式输出，关键词检索仍能找到来源",
         FALLBACK + "test_knowledge_leaves_search_available_after_budget_timeout"),
    ]),
    "OUT": ("项目需求梳理", [
        ("有效笔记生成标题、简介、岗位及阶段产出", OUTLINE),
        ("已声明岗位时过滤新增的岗位建议", OUTLINE),
        ("剔除原笔记不支持的投入时长", OUTLINE),
        ("过短笔记在调用模型前被拒绝", OUTLINE),
        ("模型返回未授权的岗位名额字段时拒绝整个响应", OUTLINE),
        ("匿名或缺少 CSRF 令牌的梳理请求被拒绝", OUTLINE),
        ("模型关闭时隐藏可用标记并返回手工梳理提示", OUTLINE),
        ("预览及无效模型输出均不会自动写入草稿", OUTLINE),
        ("普通草稿必须填写截止时间，发布前对其他账号不可见",
         FALLBACK + "test_outline_timeout_leaves_manual_draft_and_publish_available"),
        ("模型读取超时后可以手工保存并发布",
         FALLBACK + "test_outline_timeout_leaves_manual_draft_and_publish_available"),
    ]),
    "COV": ("团队覆盖说明", [
        ("用已入队技能计算覆盖与差距，只考虑本项目申请者", COVERAGE),
        ("单个剩余名额内保留部分覆盖方案，禁止标成完整覆盖", COVERAGE),
        ("单个候选人补齐所有缺口时判定为可行", COVERAGE),
        ("过期邀请退出可行组合，满员后无推荐组合", COVERAGE),
        ("非负责人及缺少 CSRF 令牌的说明请求被拒绝", EXPLANATION),
        ("说明引用真实申请编号、已有技能及岗位编号", EXPLANATION),
        ("模型给候选人编造技能时清空说明、保留覆盖结果", EXPLANATION),
        ("模型运行期间撤回的申请从候选中移除，旧说明作废", EXPLANATION),
        ("无候选时保持空结果且跳过模型", FALLBACK + "test_coverage_timeout_leaves_candidates_and_capacity_intact"),
        ("模型读取超时后保留覆盖结果、候选和名额", FALLBACK + "test_coverage_timeout_leaves_candidates_and_capacity_intact"),
    ]),
    "TASK": ("任务草稿", [
        ("只允许项目负责人生成草稿", TASKS),
        ("正确转换在队成员、允许日期及任务依赖", TASKS),
        ("过滤未知成员及超出项目周期的模型建议", TASKS),
        ("生成期间退出团队的人员不会被分配任务", TASKS),
        ("生成或预览草稿均不写入看板", TASKS),
        ("确认时拒绝已失效的成员，替换后才保存依赖", TASKS),
        ("拒绝循环依赖，禁止普通队员批量创建", BATCH),
        ("批次存在超期任务时整批拒绝", BATCH),
        ("相同确认请求只写入一次，变更同一请求被拒绝", BATCH),
        ("模型读取超时后可手工创建任务",
         FALLBACK + "test_task_drafting_timeout_leaves_manual_task_creation_available"),
    ]),
}
