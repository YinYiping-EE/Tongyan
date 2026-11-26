"""Exercise the connected five-person pilot journey on an isolated database."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy.orm import Session

from app import (coverage_model, knowledge_model, matching, matching_model, project_outline,
                 recruitment_index, task_drafts, task_risks)
from test_content_moderation import administrator, article_input, project_input
from test_w2 import account, engine
from test_w3 import invite, request, submit


def test_five_participant_trial_from_recommendation_to_task_review(monkeypatch):
    monkeypatch.delenv("TONGYAN_TEST_LIVE_HTTP", raising=False)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "local-test-key")
    owner, *students = [account() for _ in range(5)]
    admin = administrator()
    roles = ("海岸影像登记", "照片来源核对")
    skills = ("海岸影像归档", "照片来源核对")
    goal = "整理海岸照片并抽查原始记录"
    generated = {
        "fields": {"title": "海岸照片归档实践", "summary": "整理照片编号和来源", "goal": goal},
        "roles": [{"name": name, "prerequisites": "能核对记录",
                   "responsibilities": goal, "required_skills": [skill]}
                  for name, skill in zip(roles, skills, strict=True)],
        "stages": [{"title": "抽查记录", "deliverable": "编号与来源核对表"}],
    }
    monkeypatch.setattr(project_outline, "structured_chat", lambda *args, **kwargs: generated)
    outline = request(owner, "POST", "/project-outline", json={
        "notes": "整理海岸照片编号，抽查照片来源并填写复核表。", "declared_roles": list(roles),
    })
    assert request(owner, "GET", "/projects/mine") == []
    project_data = project_input(None)
    project_data.update(outline["fields"])
    project_data["roles"] = [
        dict(role, capacity=2, min_hours=4, accepts_beginners=True) for role in outline["roles"]
    ]
    draft = request(owner, "POST", "/projects", 201, json=project_data)
    project_id = draft["id"]
    base = f"/projects/{project_id}"
    request(students[0], "GET", base, 404)
    request(owner, "POST", base + "/publish")

    vector = [1.] + [0.] * 255
    second_vector = [0., 1.] + [0.] * 254

    def embed(key, user, texts):
        return [second_vector if roles[1] in content else vector for content in texts]

    for module in (matching, matching_model, recruitment_index):
        monkeypatch.setattr(module, "embed_texts", embed)
    with Session(engine) as db:
        if recruitment_index.role_index_available(db):
            recruitment_index.build_role_index(db, "local-test-key", 30)

    applicants = []
    for index, student in enumerate(students):
        group = index % 2
        role = draft["roles"][group]
        skill = skills[group]
        request(student, "PUT", "/me/profile", json={
            "display_name": f"试用成员 {index + 2}", "skills": [skill], "interest": "ai", "weekly_hours": 4,
        })
        query = {"skills": [skill], "directions": ["ai"], "weekly_hours": 4,
                 "beginners": True, "limit_directions": True}
        baseline = request(student, "POST", "/recommendations/rules", json=query)
        semantic = request(student, "POST", "/recommendations/semantic", json=query)
        assert (baseline["items"][0]["project_id"], baseline["items"][0]["role_id"]) == (project_id, role["id"])
        assert (semantic["items"][0]["project_id"], semantic["items"][0]["role_id"]) == (project_id, role["id"])
        assert semantic["items"][0]["semantic_similarity"] == 1
        applicants.append(submit(student, project_id, role["id"]))

    coverage = request(owner, "GET", base + "/coverage")
    assert coverage["groups"][0]["feasible"]

    def explain(key, user, prompt, context, max_tokens):
        group = context["groups"]["G1"]
        highlights = [{"candidate": alias, "skill": candidate["skills"][0], "check": "sample"}
                      for alias, candidate in group["candidates"].items()]
        return {"groups": [{"ref": "G1", "highlights": highlights[:2]}]}

    monkeypatch.setattr(coverage_model, "structured_chat", explain)
    comparison = request(owner, "POST", base + "/coverage/explanation")
    claim_ids = {item["application_id"] for item in comparison["explanations"][0]["highlights"]}
    assert claim_ids and claim_ids <= {applicant["id"] for applicant in applicants}
    invitations = [invite(owner, application) for application in applicants]
    assert [role["remaining_capacity"] for role in request(owner, "GET", base)["roles"]] == [2, 2]

    def accept(item):
        student, invitation = item
        path = f"/invitations/{invitation['id']}/accept"
        return request(student, "POST", path, json={"recruitment_revision": draft["recruitment_revision"]})["membership"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        members = list(pool.map(accept, zip(students, invitations, strict=True)))
    assert len({member["id"] for member in members}) == 4
    assert len(request(owner, "GET", base + "/team")["members"]) == 5
    assert [role["remaining_capacity"] for role in request(owner, "GET", base)["roles"]] == [0, 0]
    followup = request(students[0], "POST", "/knowledge/search", json={
        "question": "海岸影像登记还有名额吗？", "context_project_id": project_id,
    })
    assert followup["project"]["recruitment_status"] == "full"

    board = base + "/tasks"
    due = (datetime.fromisoformat(draft["starts_at"]) + timedelta(days=1)).isoformat()

    def make_tasks(key, user, prompt, context, max_tokens):
        assert len(context["roles"]) == 5
        return {"items": [
            {"title": "核对首批编号", "deliverable": "编号抽查表", "criteria": "保存重复编号清单",
             "member_ref": "M2", "due_at": due, "depends_on": []},
            {"title": "核对样本来源", "deliverable": "来源记录表", "criteria": "每条记录有原始来源",
             "member_ref": "M3", "due_at": due, "depends_on": [1]},
        ]}

    monkeypatch.setattr(task_drafts, "structured_chat", make_tasks)
    suggestions = request(owner, "POST", board + "/suggest", json={"stage_goal": "整理首批照片并复核来源"})["items"]
    assert {task["assignee_membership_id"] for task in suggestions} <= {member["id"] for member in members}
    assert request(owner, "GET", board)["items"] == []
    batch = {"request_id": str(uuid4()), "tasks": suggestions}
    first, second = request(owner, "POST", board + "/batch", 201, json=batch)["task_ids"]
    tasks = request(owner, "GET", board)["items"]
    assert tasks[1]["unfinished_prerequisite_ids"] == [first]

    risk = f"/tasks/{second}/risk-explanation"
    monkeypatch.setattr(task_risks, "structured_chat", lambda *args, **kwargs: {
        "recommendations": [{"ref": "T1", "action": "advance_prerequisite"}],
    })
    assert request(owner, "POST", risk)["recommendations"] == [
        {"task_id": first, "action": "advance_prerequisite"},
    ]
    assignee = next(student for student, member in zip(students, members, strict=True)
                    if member["id"] == tasks[0]["assignee_membership_id"])
    path = f"/tasks/{first}"
    request(assignee, "POST", path + "/start", json={"version": 1})
    request(assignee, "POST", path + "/submit", json={"version": 2, "output_url": "https://example.invalid/sample"})
    assert request(owner, "POST", path + "/review", json={
        "version": 3, "decision": "approve", "note": "已核对编号和抽查记录",
    })["status"] == "completed"
    assert request(owner, "GET", board)["items"][1]["unfinished_prerequisite_ids"] == []

    quote = "海岸照片编号使用采集点代号和同日顺序号。"
    article = request(owner, "POST", "/articles", 201, json=dict(article_input("海岸照片的编号核对"), body=quote * 9))
    version = f"/article-versions/{article['id']}"
    request(owner, "POST", version + "/submit")
    request(admin, "POST", version + "/review", json={"decision": "publish", "note": "自编样例已核对"})
    question = {"question": "海岸照片编号如何填写？", "context_article_id": article["article_id"]}
    monkeypatch.setattr(knowledge_model, "structured_chat", lambda *args, **kwargs: {
        "selections": [{"ref": "S1", "quote": quote}],
    })
    answer, = request(assignee, "POST", "/knowledge/answer", json=question)["items"]
    assert (answer["id"], answer["revision"], answer["excerpt"]) == (article["article_id"], 1, quote)
    request(admin, "POST", f"/admin/articles/{article['article_id']}/hide", 204)
    assert request(assignee, "POST", "/knowledge/answer", json=question) == {"items": []}
