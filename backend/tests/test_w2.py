"""Run on an isolated migrated PostgreSQL database (see docs/W2-运行与验收.md)."""
import importlib.util
import os
import secrets
from pathlib import Path
from datetime import datetime, timezone

import pytest
import httpx
from fastapi.testclient import TestClient
from sqlalchemy import text

if os.environ.get("TONGYAN_TEST_DB") != "1":
    pytest.skip("requires an isolated PostgreSQL database", allow_module_level=True)
from app import accounts
from app.accounts import ORIGIN, PREFIX, code_digest
from app.db import engine
from app.main import app

scenario_spec = importlib.util.spec_from_file_location("scenario", Path(__file__).resolve().parents[2] / "scripts/w1_scenario.py")
scenario = importlib.util.module_from_spec(scenario_spec)
scenario_spec.loader.exec_module(scenario)

def account(*, return_credentials=False):
    code = secrets.token_urlsafe(20)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO signup_codes(digest) VALUES (:d)"), {"d":code_digest(code)})
    client_args = {"base_url":ORIGIN, "headers":{"origin":ORIGIN}}
    if os.environ.get("TONGYAN_TEST_LIVE_HTTP") == "1":
        client = httpx.Client(**client_args, trust_env=False, timeout=8)
    else:
        client = TestClient(app, **client_args)
    creds = {"username":"w2_"+secrets.token_hex(5), "password":secrets.token_hex(16)+"a1"}
    assert client.post(PREFIX+"/auth/register",json=dict(creds,invite_code=code)).status_code == 201
    assert client.post(PREFIX+"/auth/register",json=dict(creds,invite_code=code)).status_code == 400
    login = client.post(PREFIX+"/auth/login",json=creds)
    assert login.status_code == 200,login.text
    client.headers["x-csrf-token"] = login.json()["csrf"]
    return (client, creds) if return_credentials else client


def test_ai_outline_does_not_write_or_invent_recruitment_terms(monkeypatch):
    from app import project_outline

    monkeypatch.delenv("TONGYAN_TEST_LIVE_HTTP", raising=False)
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    client = account()
    original = {"notes": "项目目标：整理校园植物图像。每周投入16小时。联系人 owner@example.invalid",
                "declared_roles": ["图像整理"]}
    path = PREFIX + "/project-outline"
    with TestClient(app, base_url=ORIGIN, headers={"origin": ORIGIN}) as visitor:
        assert visitor.post(path, json=original).status_code == 401
    assert client.get(path + "/capabilities").json() == {"available": False}
    disabled = client.post(path, json=original)
    assert disabled.status_code == 503 and disabled.json()["code"] == "OUTLINE_MODEL_DISABLED"

    monkeypatch.setenv("DASHSCOPE_API_KEY", "local-test-key")
    generated = {
        "fields": {"title": "校园植物图像整理", "goal": "每周投入6小时即可完成", "summary": "整理并复核图像样本"},
        "roles": [{"name": "图像整理", "responsibilities": "标记图像来源", "required_skills": ["Python"]},
                  {"name": "宣发运营", "responsibilities": "推广项目"}],
        "stages": [{"title": "样本复核", "deliverable": "输出带编号的抽查记录"}],
    }

    def stub(key, user_id, prompt, context, max_tokens):
        assert key == "local-test-key" and "owner@example.invalid" not in context["notes"]
        assert context["declared_roles"] == ["图像整理"]
        assert "JSON" in prompt
        return generated

    monkeypatch.setattr(project_outline, "structured_chat", stub)
    assert client.get(path + "/capabilities").json() == {"available": True}
    assert client.post(path, json=original, headers={"x-csrf-token": ""}).status_code == 403
    assert client.post(path, json={"notes": "做个项目"}).status_code == 422
    response = client.post(path, json=original)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "fields": {"title": "校园植物图像整理", "summary": "整理并复核图像样本"},
        "roles": [generated["roles"][0]], "stages": generated["stages"],
    }
    original["notes"] += "。12月8日 18:00 截止。"
    generated["fields"]["goal"] = "每周投入6至16小时"
    generated["fields"]["expected_output"] = "12月8日 23:00 截止"
    revised = client.post(path, json=original)
    assert revised.status_code == 200
    assert revised.json() == response.json()
    generated["roles"][0]["capacity"] = 20
    assert client.post(path, json=original).status_code == 502
    assert client.get(PREFIX + "/projects/mine").json() == []


def test_reusable_invite_accepts_multiple_distinct_accounts(monkeypatch):
    code = os.environ.get("TONGYAN_TEST_REUSABLE_INVITE")
    options = {"base_url": ORIGIN, "headers": {"origin": ORIGIN}}
    if code and os.environ.get("TONGYAN_TEST_LIVE_HTTP") == "1":
        client = httpx.Client(**options, trust_env=False, timeout=8)
    else:
        code = secrets.token_urlsafe(24)
        monkeypatch.setattr(accounts, "REUSABLE_INVITE_SHA256", code_digest(code))
        client = TestClient(app, **options)
    with client:
        path = PREFIX + "/auth/register"
        fields = {"username": "reusable_" + secrets.token_hex(5), "password": secrets.token_hex(16) + "a1"}
        assert client.post(path, json=fields).status_code == 422
        assert client.post(path, json=dict(fields, invite_code=code + "x")).status_code == 400
        assert client.post(path, json=dict(fields, invite_code=code)).status_code == 201
        assert client.post(path, json=dict(fields, invite_code=code)).status_code == 409
        second = dict(fields, username="reusable_" + secrets.token_hex(5), invite_code=code)
        assert client.post(path, json=second).status_code == 201


def test_two_accounts_and_role_intersection():
    owner, reader = account(), account()
    source = scenario.build_scenario(datetime.now(timezone.utc))
    direction = "ai-"+secrets.token_hex(5)
    ids = []
    for sample in source["projects"][:2]:
        data = {k:v for k,v in sample.items() if k not in ("id","status","owner_id","roles")}
        data.update(title=f"{sample['title']} {direction}", direction=direction,
                    roles=[{k:v for k,v in r.items() if k!="id"} for r in sample["roles"]])
        saved = owner.post(PREFIX+"/projects",json=data)
        assert saved.status_code == 201,saved.text
        pid = saved.json()["id"]
        path = f"{PREFIX}/projects/{pid}"
        assert reader.get(path).status_code == 404
        lookup = reader.post(PREFIX+"/knowledge/search", json={"question": "这个项目还有名额吗？", "project_id": pid})
        assert lookup.json() == {"kind": "unavailable"}
        follow_up = reader.post(PREFIX+"/knowledge/search", json={"question": "还剩几个名额？", "context_project_id": pid})
        assert follow_up.json() == {"kind": "unavailable", "context_unavailable": True}
        assert reader.put(path,json=data).status_code == 404
        data["goal"] += "（复核稿）"
        old_token = saved.json()["draft_token"]
        edited = owner.put(path,json=dict(data, draft_token=old_token))
        assert edited.status_code == 200, edited.text
        assert edited.json()["goal"] == data["goal"]
        new_token = edited.json()["draft_token"]
        assert old_token != new_token
        assert owner.put(path,json=dict(data, draft_token=old_token)).json()["code"] == "DRAFT_CHANGED"
        assert owner.post(path+"/publish",json={"draft_token":old_token}).json()["code"] == "DRAFT_CHANGED"
        assert reader.get(path).status_code == 404
        assert reader.post(path+"/publish").status_code == 404
        assert owner.post(path+"/publish",headers={"x-csrf-token":"bad"}).status_code == 403
        for _ in range(2):
            assert owner.post(path+"/publish",json={"draft_token":new_token}).status_code == 200
        assert owner.put(path,json=data).status_code == 409
        ids.append(pid)
    result = reader.get(PREFIX+"/projects",params=dict(direction=direction,beginners="true",max_hours=4))
    assert result.status_code == 200,result.text
    assert [(p["id"],[r["name"] for r in p["roles"]]) for p in result.json()["items"]] == [(ids[0],["样本标注"])]
    assert reader.get(f"{PREFIX}/projects/{ids[0]}").json()["roles"][1]["min_hours"] == 6
    other_title = reader.get(f"{PREFIX}/projects/{ids[1]}").json()["title"]
    lookup = reader.post(PREFIX+"/knowledge/search", json={
        "question": f"“{other_title}”还有名额吗？", "context_project_id": ids[0],
    })
    fact = lookup.json()["project"]
    assert fact["id"] == ids[1]
    assert fact["recruitment_status"] == "published"
    detail = reader.get(f"{PREFIX}/projects/{ids[1]}").json()
    assert fact["deadline"] == detail["deadline"]
    assert [(role["id"], role["remaining_capacity"]) for role in fact["roles"]] == [
        (role["id"], role["remaining_capacity"]) for role in detail["roles"]
    ]
    fresh = reader.post(PREFIX+"/knowledge/search", json={
        "question": "这个项目还有名额吗？", "context_project_id": ids[1],
    })
    assert fresh.json()["project"]["id"] == ids[1]
    roles = reader.get(f"{PREFIX}/projects/{ids[0]}").json()["roles"]
    role_context = {"context_project_id": ids[0], "context_role_id": roles[0]["id"]}
    for question, expected in (
        ("能学到什么？", [roles[0]["id"]]),
        ("还需要先学什么？", [roles[0]["id"]]),
        ("我会 Python，每周 4 小时，适合吗？", [roles[0]["id"]]),
        ("样本标注每周要多久？", [roles[0]["id"]]),
        ("“样本标注”还剩空位吗？", [roles[0]["id"]]),
        ("模型训练的基础要求是什么？", [roles[1]["id"]]),
        ("每周需要多少时间？", [roles[0]["id"]]),
        ("这个岗位还有名额吗？", [roles[0]["id"]]),
        ("整个项目有多少个名额？", []),
    ):
        scoped = reader.post(PREFIX+"/knowledge/search", json={"question": question, **role_context}).json()
        assert scoped["project"]["id"] == ids[0] and scoped.get("role_ids", []) == expected
    learning = reader.post(PREFIX+"/knowledge/search", json={"question": "我能学到什么？", **role_context}).json()
    assert learning["guidance"] == {"learning": True, "fit": False}
    plan = reader.post(PREFIX+"/knowledge/search", json={"question": "每周四小时合适吗？推荐学习路线", **role_context}).json()
    assert plan["guidance"] == {"learning": True, "fit": True}
    assert plan["role_ids"] == [roles[0]["id"]]
    assert plan["project"]["direction"] == reader.get(f"{PREFIX}/projects/{ids[0]}").json()["direction"]
    assert learning["project"]["roles"][0]["responsibilities"] == roles[0]["responsibilities"]
    assert learning["project"]["roles"][0]["required_skills"] == roles[0]["required_skills"]
    assert "guidance" not in fresh.json()
    wrong_role = reader.post(PREFIX+"/knowledge/search", json={
        "question": "还剩几个名额？", "context_project_id": ids[0], "context_role_id": detail["roles"][0]["id"],
    }).json()
    assert wrong_role["project"]["id"] == ids[0] and "role_ids" not in wrong_role
    unmatched = reader.post(PREFIX+"/knowledge/search", json={
        "question": "“其他比赛小组”的样本标注还有名额吗？", **role_context,
    })
    assert unmatched.json() == {"kind": "unavailable"}
    token = reader.cookies.get("tongyan_session")
    assert reader.post(PREFIX+"/auth/logout").status_code == 204
    reader.cookies.set("tongyan_session",token)
    assert reader.get(PREFIX+"/auth/me").status_code == 401
