from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from uuid import uuid4

from app import model_gateway, task_risks
from test_w2 import account
from test_w3 import invite, profile, project, request, submit


def join(owner, student, project_id, role_id):
    profile(student)
    invitation = invite(owner, submit(student, project_id, role_id))
    return request(student, "POST", f"/invitations/{invitation['id']}/accept")["membership"]["id"]


def task_input(assignee, **overrides):
    return dict({
        "title": "标注首批样本",
        "deliverable": "提供带样本编号的标注表",
        "criteria": "全表无重复编号，逐项完成复核",
        "deadline": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(),
        "assignee_membership_id": assignee,
    }, **overrides)


def test_correct_pending_submission_before_deadline():
    from sqlalchemy import text
    from test_w2 import engine

    owner, student = account(), account()
    project_id, role_id = project(owner)
    member = join(owner, student, project_id, role_id)
    path = f"/projects/{project_id}/tasks"
    task = request(owner, "POST", path, 201, json=task_input(member))
    path = f"/tasks/{task['id']}"
    request(student, "POST", path + "/start", json={"version": 1})
    old = "https://example.com/plan"
    new = "https://example.com/receipt"
    request(student, "POST", path + "/submit", json={"version": 2, "output_url": old})
    edit = {"version": 3, "output_url": new}
    assert request(owner, "POST", path + "/submit", 403, json=edit)["code"] == "ASSIGNEE_REQUIRED"
    result = request(student, "POST", path + "/submit", json=edit)
    assert (result["status"], result["version"], result["output_url"]) == ("awaiting_review", 4, new)
    assert request(student, "POST", path + "/submit", json=dict(edit, version=4))["version"] == 4
    review = {"version": 3, "decision": "approve", "note": "核对回执"}
    assert request(owner, "POST", path + "/review", 409, json=review)["code"] == "VERSION_CONFLICT"
    history = request(owner, "GET", path + "/history")["items"]
    assert [event["after_state"]["output_url"] for event in history[-2:]] == [old, new]
    with engine.begin() as conn:
        conn.execute(text("UPDATE team_tasks SET deadline=now()-interval '1 minute' WHERE id=:id"), {"id": task["id"]})
    late = {"version": 4, "output_url": old}
    assert request(student, "POST", path + "/submit", 409, json=late)["code"] == "TASK_DEADLINE_PASSED"
    approved = request(owner, "POST", path + "/review", json=dict(review, version=4))
    assert approved["output_url"] == new
    assert request(student, "POST", path + "/submit", 409, json=dict(late, version=5))["code"] == "TASK_STATE"


def test_task_batch_is_atomic_and_retry_safe():
    owner, student = account(), account()
    project_id, role_id = project(owner)
    member = join(owner, student, project_id, role_id)
    board = f"/projects/{project_id}/tasks"
    first = task_input(member, draft_id=1)
    second = task_input(member, draft_id=2, title="复核标注结果", draft_prerequisites=[1])
    payload = {"request_id": str(uuid4()), "tasks": [first, second]}

    request(student, "POST", board+"/batch", 403, json=payload)
    cycle = dict(payload, tasks=[dict(first, draft_prerequisites=[2]), second])
    assert request(owner, "POST", board+"/batch", 409, json=cycle)["code"] == "TASK_CYCLE"
    invalid = dict(payload, tasks=[first, dict(second, deadline="2099-01-01T00:00:00Z")])
    assert request(owner, "POST", board+"/batch", 422, json=invalid)["code"] == "TASK_AFTER_PROJECT_END"
    assert request(owner, "GET", board)["items"] == []

    result = request(owner, "POST", board+"/batch", 201, json=payload)
    assert request(owner, "POST", board+"/batch", 201, json=payload) == result
    changed = dict(payload, tasks=[first, dict(second, title="更新复核标题")])
    assert request(owner, "POST", board+"/batch", 409, json=changed)["code"] == "TASK_BATCH_ALREADY_SAVED"
    tasks = request(student, "GET", board)["items"]
    assert [task["id"] for task in tasks] == result["task_ids"]
    assert tasks[1]["prerequisite_ids"] == [tasks[0]["id"]]
    for task in tasks:
        history = request(owner, "GET", f"/tasks/{task['id']}/history")["items"]
        assert [event["action"] for event in history] == ["created"]


def test_ai_task_drafts_recheck_members_and_require_confirmation(monkeypatch):
    monkeypatch.delenv("TONGYAN_TEST_LIVE_HTTP", raising=False)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "local-test-key")
    owner, student, outsider = account(), account(), account()
    project_id, role_id = project(owner)
    member = join(owner, student, project_id, role_id)
    project_path = f"/projects/{project_id}"
    board = project_path + "/tasks"
    path = board + "/suggest"
    goal = {"stage_goal": "整理图像样本，交付首轮标注表。联系人 test@example.invalid"}
    now = datetime.now(timezone.utc)
    details = request(owner, "GET", project_path)
    due = (datetime.fromisoformat(details["starts_at"]) + timedelta(days=1)).isoformat()
    first = {"title": "整理样本并标注", "deliverable": "首轮样本标注表", "criteria": "所有行有图像编号",
             "member_ref": "M2", "due_at": due, "depends_on": []}
    second = dict(first, title="复核样本标注", member_ref="M3", due_at=(now + timedelta(days=999)).isoformat(),
                  depends_on=[1])
    calls = 0

    class Provider:
        def __init__(self, host, timeout):
            assert host == "dashscope.aliyuncs.com" and timeout == 6

        def request(self, method, endpoint, body, headers):
            assert (method, endpoint) == ("POST", "/compatible-mode/v1/chat/completions")
            payload = json.loads(body)
            context = json.loads(payload["messages"][1]["content"])
            assert context["roles"] == {"M1": "项目负责人", "M2": "样本标注"}
            assert "test@example.invalid" not in context["stage_goal"]
            assert set(context) == {"roles", "project_goal", "expected_output", "stage_goal",
                                    "earliest_deadline", "latest_deadline"}

        def getresponse(self):
            nonlocal calls
            calls += 1
            if calls == 2:
                request(owner, "POST", f"{project_path}/team/members/{member}/remove")
            items = [first, second] if calls < 2 else [first]
            response = BytesIO(json.dumps({"choices": [{
                "finish_reason": "stop", "message": {"content": json.dumps({"items": items})},
            }]}).encode())
            response.status = 200
            return response

        def close(self):
            pass

    monkeypatch.setattr(model_gateway, "HTTPSConnection", Provider)
    assert request(owner, "GET", board)["model_available"]
    assert "model_available" not in request(student, "GET", board)
    request(student, "POST", path, 403, json=goal)
    request(outsider, "POST", path, 404, json=goal)
    a, b = request(owner, "POST", path, json=goal)["items"]
    assert a["assignee_membership_id"] == member and datetime.fromisoformat(a["deadline"]) == datetime.fromisoformat(due)
    assert b["assignee_membership_id"] is None and b["deadline"] is None and b["draft_prerequisites"] == [1]
    assert request(owner, "GET", board)["items"] == []

    assert request(owner, "POST", path, json=goal)["items"][0]["assignee_membership_id"] is None
    assert request(owner, "GET", board)["items"] == []
    payload = {"request_id": str(uuid4()), "tasks": [a]}
    assert request(owner, "POST", board + "/batch", 422, json=payload)["code"] == "INVALID_ASSIGNEE"
    owner_member = request(owner, "GET", project_path + "/team")["members"][0]["id"]
    payload["tasks"] = [dict(a, assignee_membership_id=owner_member),
                        dict(b, assignee_membership_id=owner_member, deadline=due)]
    saved = request(owner, "POST", board + "/batch", 201, json=payload)
    assert request(owner, "GET", board)["items"][1]["prerequisite_ids"] == saved["task_ids"][:1]


def test_ai_task_risk_uses_current_task_evidence_and_never_writes(monkeypatch):
    monkeypatch.delenv("TONGYAN_TEST_LIVE_HTTP", raising=False)
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    owner, student, outsider = account(), account(), account()
    project_id, role_id = project(owner)
    member = join(owner, student, project_id, role_id)
    board = f"/projects/{project_id}/tasks"
    first = request(owner, "POST", board, 201, json=task_input(member))
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    task = request(owner, "POST", board, 201, json=task_input(
        member, title="内部任务 test@example.invalid", deadline=past, prerequisite_ids=[first["id"]]))
    path = f"/tasks/{task['id']}/risk-explanation"
    dependency = f"/tasks/{first['id']}"
    request(student, "POST", dependency + "/start", json={"version": 1})
    request(student, "POST", dependency + "/submit", json={"version": 2, "output_url": "https://example.invalid/private"})
    assert request(owner, "POST", path, 503)["code"] == "TASK_MODEL_DISABLED"
    assert "risk_explanation_available" not in request(owner, "GET", board)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "local-test-key")
    assert request(owner, "GET", board)["risk_explanation_available"]
    assert "risk_explanation_available" not in request(student, "GET", board)
    calls = 0

    def choose(key, user_id, prompt, context, max_tokens):
        nonlocal calls
        calls += 1
        assert context["overdue"] and context["unfinished_count"] == 1
        assert set(context["options"]) == {"T0", "T1"}
        assert context["options"]["T0"]["status"] == "todo"
        assert context["options"]["T1"]["actions"] == ["review_prerequisite"]
        assert "private" not in json.dumps(context) and "example.invalid" not in json.dumps(context)
        assert all(set(item) == {"status", "deadline", "actions"} for item in context["options"].values())
        if calls == 2:
            return {"recommendations": [{"ref": "T8", "action": "review_prerequisite"}]}
        if calls == 3:
            return {"recommendations": [{"ref": "T1", "action": "split_deliverable"}]}
        if calls == 4:
            return {}
        if calls == 5:
            request(owner, "POST", dependency + "/review",
                    json={"version": 3, "decision": "approve", "note": "结果已核对"})
        return {"recommendations": [{"ref": "T1", "action": "review_prerequisite"},
                                    {"ref": "T0", "action": "confirm_progress"}]}

    monkeypatch.setattr(task_risks, "structured_chat", choose)
    request(student, "POST", path, 403)
    request(outsider, "POST", path, 404)
    request(owner, "POST", path, 403, headers={"x-csrf-token": ""})
    assert calls == 0
    before = request(owner, "GET", board)
    assert request(owner, "POST", path) == {
        "task_id": task["id"], "version": task["version"],
        "recommendations": [{"task_id": first["id"], "action": "review_prerequisite"},
                            {"task_id": task["id"], "action": "confirm_progress"}],
    }
    for _ in range(3):
        assert request(owner, "POST", path, 502)["code"] == "TASK_RISK_MODEL_UNAVAILABLE"
    assert request(owner, "GET", board) == before
    assert [item["action"] for item in request(owner, "GET", f"/tasks/{task['id']}/history")["items"]] == ["created"]
    assert request(owner, "POST", path, 409)["code"] == "TASK_RISK_CHANGED"
    assert request(owner, "POST", dependency + "/risk-explanation", 409)["code"] == "TASK_RISK_CHANGED"
    assert calls == 5


def test_contact_is_private_unless_shared_with_current_teammates():
    owner, student, outsider = account(), account(), account()
    project_id, role_id = project(owner)
    path = f"/projects/{project_id}"
    team = path+"/team"
    details = {"display_name": "联调学生", "skills": ["Python"], "interest": "ai", "weekly_hours": 4}
    contact = "student@example.com"
    saved = request(student, "PUT", "/me/profile", json=dict(details, contact=contact))
    assert saved["contact"] == contact and not saved["share_contact"]

    application = submit(student, project_id, role_id)
    invitation = invite(owner, application)
    request(student, "GET", team, 404)
    request(student, "POST", f"/invitations/{invitation['id']}/accept")

    def teammate_contact():
        return request(owner, "GET", team)["members"][1]["contact"]

    assert teammate_contact() is None
    request(student, "PUT", "/me/profile", json=dict(details, share_contact=True))
    saved = request(student, "PUT", "/me/profile", json=details)
    assert saved["share_contact"] and teammate_contact() == contact
    request(outsider, "GET", team, 404)
    assert contact not in str(request(outsider, "GET", path))
    assert "contact" not in request(owner, "GET", path+"/applications")["items"][0]["profile_snapshot"]

    request(student, "PUT", "/me/profile", json=dict(details, share_contact=False))
    assert teammate_contact() is None
    assert request(student, "GET", "/me/profile")["contact"] == contact
    saved = request(student, "PUT", "/me/profile", json=dict(details, contact="  ", share_contact=True))
    assert saved["contact"] is None and not saved["share_contact"]
    request(student, "PUT", "/me/profile", json=dict(details, contact=contact, share_contact=True))
    request(student, "POST", team+"/leave")
    request(student, "GET", team, 404)
    assert len(request(owner, "GET", team)["members"]) == 1


def test_resource_link_report_and_review_follow_the_current_link_version():
    owner, student, outsider = account(), account(), account()
    project_id, role_id = project(owner)
    join(owner, student, project_id, role_id)
    listing = f"/projects/{project_id}/resources"
    original = {"name": "团队资料", "url": "https://example.com/original", "description": "样本核对说明"}
    entry = request(owner, "POST", listing, 201, json=original)
    target = f"/resources/{entry['id']}"
    review = target + "/link-status"
    feedback = {"target_type": "resource", "target_id": entry["id"], "category": "broken_link",
                "description": "打开链接后无法看到对应文档", "resource_version": entry["version"]}
    assert entry["link_status"] == "unchecked"
    request(outsider, "POST", "/feedback", 404, json=feedback)
    request(outsider, "PUT", review, 404, json={"version": 1, "status": "broken"})
    request(student, "PUT", review, 403, json={"version": 1, "status": "broken"})

    report = request(student, "POST", "/feedback", 201, json=feedback)
    updated = request(student, "GET", listing)["items"][0]
    assert updated["link_status"] == "reported" and updated["version"] == 2
    assert set(updated) == set(entry) and updated["author_id"] == entry["author_id"] != report["author_id"]
    assert request(owner, "PUT", review, 409, json={"version": 1, "status": "broken"})["code"] == "VERSION_CONFLICT"
    broken = request(owner, "PUT", review, json={"version": 2, "status": "broken"})
    same_link = request(owner, "PUT", target, json=dict(original, name="新标题", version=broken["version"]))
    assert same_link["link_status"] == "broken"
    replacement = request(owner, "PUT", target, json=dict(original, url="https://example.com/new", version=same_link["version"]))
    assert replacement["link_status"] == "unchecked"
    request(student, "POST", "/feedback", 409, json=dict(feedback, resource_version=broken["version"]))
    assert request(student, "GET", listing)["items"][0]["link_status"] == "unchecked"
    working = request(owner, "PUT", review, json={"version": replacement["version"], "status": "working"})
    assert working["link_status"] == "working"
    assert [item["id"] for item in request(student, "GET", "/me/feedback")["items"]] == [report["id"]]
    request(student, "POST", f"/projects/{project_id}/team/leave")
    request(student, "POST", "/feedback", 404, json=dict(feedback, resource_version=working["version"]))


def test_task_assignment_dependencies_and_review():
    owner, student, outsider = account(), account(), account()
    project_id, role_id = project(owner)
    member_id = join(owner, student, project_id, role_id)
    board = f"/projects/{project_id}/tasks"
    other_id, _ = project(owner)
    other_owner = request(owner, "GET", f"/projects/{other_id}/team")["members"][0]["id"]
    other_task = request(owner, "POST", f"/projects/{other_id}/tasks", 201, json=task_input(other_owner))
    request(outsider, "GET", board, 404)
    request(student, "POST", board, 403, json=task_input(member_id))
    assert request(owner, "POST", board, 422, json=task_input(other_owner))["code"] == "INVALID_ASSIGNEE"
    assert request(owner, "POST", board, 422, json=task_input(member_id,
        prerequisite_ids=[other_task["id"]]))["code"] == "INVALID_PREREQUISITE"
    assert request(owner, "POST", board, 422, json=task_input(member_id,
        deadline="2099-01-01T00:00:00Z"))["code"] == "TASK_AFTER_PROJECT_END"

    first = request(owner, "POST", board, 201, json=task_input(member_id))
    second = request(owner, "POST", board, 201, json=task_input(member_id,
        prerequisite_ids=[first["id"]]))
    assert second["unfinished_prerequisite_ids"] == [first["id"]]
    member_tasks = request(student, "GET", "/me/action-items")["tasks"]
    assert {(item["id"], item["action"]) for item in member_tasks} == {(first["id"], "work"), (second["id"], "work")}
    assert request(outsider, "GET", "/me/action-items")["tasks"] == []
    path = f"/tasks/{first['id']}"
    assert request(owner, "PUT", path, 409, json=task_input(member_id, version=1,
        prerequisite_ids=[second["id"]]))["code"] == "TASK_CYCLE"
    request(owner, "POST", path+"/start", 403, json={"version":1})
    started = request(student, "POST", path+"/start", json={"version":1})
    assert started["status"] == "in_progress"
    assert request(student, "POST", path+"/submit", 409,
        json={"version":1, "output_url":"https://example.com/report"})["code"] == "VERSION_CONFLICT"
    submitted = request(student, "POST", path+"/submit",
        json={"version":2, "output_url":"https://example.com/report"})
    assert submitted["status"] == "awaiting_review"
    owner_tasks = request(owner, "GET", "/me/action-items")["tasks"]
    assert next(item["action"] for item in owner_tasks if item["id"] == first["id"]) == "review"
    assert first["id"] not in {item["id"] for item in request(student, "GET", "/me/action-items")["tasks"]}
    request(student, "POST", path+"/review", 403, json={"version":3,"decision":"approve","note":"通过"})
    returned = request(owner, "POST", path+"/review", json={"version":3,"decision":"return","note":"增加复核列"})
    assert returned["status"] == "in_progress"
    request(student, "POST", path+"/submit", json={"version":4,"output_url":"https://example.com/revised"})
    completed = request(owner, "POST", path+"/review", json={"version":5,"decision":"approve","note":"复核完成"})
    assert completed["status"] == "completed"
    assert first["id"] not in {item["id"] for item in request(owner, "GET", "/me/action-items")["tasks"]}
    assert request(owner, "GET", board)["items"][1]["unfinished_prerequisite_ids"] == []
    history = request(owner, "GET", path+"/history")["items"]
    assert [event["action"] for event in history] == ["created","started","submitted","returned","submitted","approved"]
    assert history[-1]["before_state"]["status"] == "awaiting_review"
    assert history[-1]["after_state"]["status"] == "completed"


def test_private_links_departure_and_reassignment():
    owner, student, outsider = account(), account(), account()
    project_id, role_id = project(owner)
    member_id = join(owner, student, project_id, role_id)
    team = f"/projects/{project_id}/team"
    board = f"/projects/{project_id}/tasks"
    links = f"/projects/{project_id}/resources"
    entry = {"name":"样本规范","description":"本团队使用的标注规范","url":"https://example.com/spec"}
    request(student, "POST", links, 422, json=dict(entry, url="javascript:alert(1)"))
    request(student, "POST", links, 422, json=dict(entry, url="https://example.com/"+"a"*2048))
    saved = request(student, "POST", links, 201, json=entry)
    request(outsider, "GET", links, 404)
    assert request(owner, "GET", links)["items"][0]["id"] == saved["id"]
    revised = request(student, "PUT", f"/resources/{saved['id']}",
        json=dict(entry, version=1, url="https://example.com/revised"))
    assert revised["version"] == 2
    task = request(owner, "POST", board, 201, json=task_input(member_id))
    task_path = f"/tasks/{task['id']}"
    first_output = "https://example.com/initial-result"
    request(student, "POST", task_path+"/start", json={"version":1})
    request(student, "POST", task_path+"/submit", json={"version":2,"output_url":first_output})
    finished = request(owner, "POST", board, 201, json=task_input(member_id, title="完成标注复核"))
    finished_path = f"/tasks/{finished['id']}"
    request(student, "POST", finished_path+"/start", json={"version":1})
    request(student, "POST", finished_path+"/submit", json={"version":2,"output_url":"https://example.com/final-review"})
    request(owner, "POST", finished_path+"/review", json={"version":3,"decision":"approve","note":"已核对"})
    request(student, "POST", team+"/leave")
    request(student, "GET", links, 404)
    request(student, "GET", board, 404)
    request(student, "GET", team, 404)
    assert request(student, "GET", "/me/teams")["items"] == []
    assert request(student, "GET", "/me/action-items")["tasks"] == []
    assert request(owner, "GET", f"/projects/{project_id}")["roles"][0]["remaining_capacity"] == 1
    request(student, "GET", task_path+"/history", 404)
    request(outsider, "GET", task_path+"/history", 404)
    moved, retained = request(owner, "GET", board)["items"]
    assert moved["needs_reassignment"] and moved["assignee_membership_id"] is None
    owner_tasks = request(owner, "GET", "/me/action-items")["tasks"]
    assert (moved["id"], "assign") in {(item["id"], item["action"]) for item in owner_tasks}
    assert moved["output_url"] is None
    assert (retained["status"], retained["assignee_name"], retained["assignee_departed"]) == ("completed", "联调学生", True)
    original_history = request(owner, "GET", task_path+"/history")["items"]
    submitted, departed = original_history[-2:]
    assert submitted["action"] == "submitted" and submitted["actor_name"] == "联调学生"
    assert submitted["after_state"]["output_url"] == first_output
    assert departed["action"] == "assignee_departed" and departed["actor_name"] == "联调学生"
    assert departed["before_state"]["assignee_membership_id"] == member_id
    assert departed["previous_assignee_name"] == "联调学生" and departed["next_assignee_name"] is None
    new_member = join(owner, outsider, project_id, role_id)
    request(outsider, "PUT", "/me/profile", json={
        "display_name": "接手成员", "skills": ["Python"], "interest": "ai", "weekly_hours": 4,
    })
    assigned = request(owner, "PUT", task_path, json=task_input(new_member, version=moved["version"]))
    assert not assigned["needs_reassignment"]
    assert assigned["assignee_name"] == "接手成员" and not assigned["assignee_departed"]
    reassigned = request(outsider, "GET", task_path+"/history")["items"][-1]
    assert reassigned["action"] == "reassigned" and reassigned["actor_name"] != "接手成员"
    assert reassigned["previous_assignee_name"] is None and reassigned["next_assignee_name"] == "接手成员"
    request(outsider, "POST", task_path+"/start", json={"version":assigned["version"]})
    second_output = "https://example.com/updated-result"
    request(outsider, "POST", task_path+"/submit", json={"version":assigned["version"]+1,"output_url":second_output})
    history = request(owner, "GET", task_path+"/history")["items"]
    assert [event["after_state"]["output_url"] for event in history if event["action"] == "submitted"] == [first_output, second_output]
    request(owner, "POST", team+f"/members/{new_member}/remove")
    request(outsider, "GET", links, 404)
    assert request(owner, "GET", board)["items"][0]["needs_reassignment"]
