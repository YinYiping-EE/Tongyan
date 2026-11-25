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
        edited = owner.put(path,json=data)
        assert edited.status_code == 200, edited.text
        assert edited.json()["goal"] == data["goal"]
        assert reader.post(path+"/publish").status_code == 404
        assert owner.post(path+"/publish",headers={"x-csrf-token":"bad"}).status_code == 403
        assert owner.post(path+"/publish").status_code == 200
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
    assert lookup.json()["project"]["id"] == ids[1]
    token = reader.cookies.get("tongyan_session")
    assert reader.post(PREFIX+"/auth/logout").status_code == 204
    reader.cookies.set("tongyan_session",token)
    assert reader.get(PREFIX+"/auth/me").status_code == 401
