from datetime import datetime, timedelta
import json
from secrets import token_hex

import pytest

from test_w2 import PREFIX, account
from test_w3 import request, submit
from test_matching import project, save_profile
from test_content_moderation import administrator, article_input, project_input
from test_team_workspace import task_input
from app import model_gateway


@pytest.fixture
def timed_out_provider(monkeypatch):
    monkeypatch.delenv("TONGYAN_TEST_LIVE_HTTP", raising=False)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "local-test-key")
    calls = []

    class Provider:
        def __init__(self, host, timeout):
            pass

        def request(self, method, path, **kwargs):
            calls.append(path)

        def getresponse(self):
            raise TimeoutError("simulated provider read timeout")

        def close(self):
            pass

    monkeypatch.setattr(model_gateway, "HTTPSConnection", Provider)
    return calls


def test_recommendation_keeps_rule_results_after_timeout(timed_out_provider):
    owner, student = account(), account()
    direction = "timeout-" + token_hex(5)
    draft = project(owner, direction, ["Python"])
    query = {"skills": ["Python"], "directions": [direction], "weekly_hours": 4,
             "limit_directions": True}
    baseline = request(student, "POST", "/recommendations/rules", json=query)
    assert [item["project_id"] for item in baseline["items"]] == [draft["id"]]
    assert request(student, "POST", "/recommendations/semantic", json=query)["items"] == baseline["items"]
    assert timed_out_provider == ["/compatible-mode/v1/embeddings"]


def test_knowledge_leaves_search_available_after_budget_timeout(monkeypatch, timed_out_provider):
    from app import knowledge

    admin, author = administrator(), account()
    quote = "需要单独记录光电频率校准误差。"
    article = dict(article_input("光电频率校准记录"), body=quote * 12, direction="光电测量")
    draft = request(author, "POST", "/articles", 201, json=article)
    version = f"/article-versions/{draft['id']}"
    request(author, "POST", version + "/submit")
    request(admin, "POST", version + "/review", json={"decision": "publish", "note": "已核对"})
    query = {"question": "光电频率校准怎么记录？"}

    # Advance the model clock only after the request is sent, without delaying the test.
    real_monotonic = model_gateway.monotonic

    def model_clock():
        return real_monotonic() + (knowledge.ANSWER_TIMEOUT if timed_out_provider else 0)

    monkeypatch.setattr(model_gateway, "monotonic", model_clock)
    response = author.post(PREFIX + "/knowledge/answer", json=query, headers={"Accept": "text/event-stream"})
    assert response.status_code == 200
    frames = response.text.strip().split("\n\n")
    event, data = frames[-1].splitlines()
    assert event == "event: error"
    assert json.loads(data.removeprefix("data: ")) == {"code": "ANSWER_TIMEOUT"}
    assert all(not frame.startswith(("event: source", "event: delta")) for frame in frames)
    assert timed_out_provider == ["/compatible-mode/v1/chat/completions"]
    sources = request(author, "POST", "/knowledge/search", json=query)["items"]
    assert any(item["id"] == draft["article_id"] and quote in item["excerpt"] for item in sources)


def test_outline_timeout_leaves_manual_draft_and_publish_available(timed_out_provider):
    owner, reader = account(), account()
    result = request(owner, "POST", "/project-outline", 502, json={"notes": "整理校园植物图像并核对样本编号。"})
    assert result["code"] == "OUTLINE_MODEL_UNAVAILABLE"
    assert timed_out_provider == ["/compatible-mode/v1/chat/completions"]
    assert request(owner, "GET", "/projects/mine") == []

    data = project_input(None)
    request(owner, "POST", "/projects", 422, json={key: value for key, value in data.items() if key != "deadline"})
    draft = request(owner, "POST", "/projects", 201, json=data)
    path = f"/projects/{draft['id']}"
    request(reader, "GET", path, 404)
    request(owner, "POST", path + "/publish")
    assert request(reader, "GET", path)["id"] == draft["id"]


def test_coverage_timeout_leaves_candidates_and_capacity_intact(timed_out_provider):
    owner, student = account(), account()
    draft = project(owner, "ai", ["Python"])
    path = f"/projects/{draft['id']}/coverage"
    empty = request(owner, "GET", path)
    assert empty["groups"] == []
    assert request(owner, "POST", path + "/explanation") == {
        "coverage": empty, "explanations": [], "changed": False,
    }
    assert timed_out_provider == []

    save_profile(student, ["Python"], "ai")
    application = submit(student, draft["id"], draft["roles"][0]["id"])
    current = request(owner, "GET", path)
    assert current["groups"][0]["candidates"][0]["application_id"] == application["id"]
    assert request(owner, "POST", path + "/explanation") == {
        "coverage": current, "explanations": [], "changed": False,
    }
    assert request(owner, "GET", path) == current
    assert timed_out_provider == ["/compatible-mode/v1/chat/completions"]


def test_task_drafting_timeout_leaves_manual_task_creation_available(timed_out_provider):
    owner = account()
    draft = project(owner, "ai", ["Python"])
    path = f"/projects/{draft['id']}"
    board = path + "/tasks"
    result = request(owner, "POST", board + "/suggest", 502, json={"stage_goal": "整理图像并交付样本表。"})
    assert result["code"] == "TASK_MODEL_UNAVAILABLE"
    assert timed_out_provider == ["/compatible-mode/v1/chat/completions"]
    assert request(owner, "GET", board)["items"] == []

    member = request(owner, "GET", path + "/team")["members"][0]["id"]
    deadline = (datetime.fromisoformat(draft["starts_at"]) + timedelta(days=1)).isoformat()
    task = request(owner, "POST", board, 201, json=task_input(member, deadline=deadline))
    assert [item["id"] for item in request(owner, "GET", board)["items"]] == [task["id"]]
