from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import secrets
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from test_w2 import ORIGIN, account, app, engine
from test_w3 import invite, request, submit
from test_team_workspace import join
from test_content_moderation import administrator, article_input
from app import coverage_model, matching, matching_intent, model_gateway, recruitment_index


def save_profile(client, skills, interest, hours=4):
    request(client,"PUT","/me/profile",json={"display_name":"规则匹配联调学生","skills":skills,
            "interest":interest,"weekly_hours":hours})


def project(owner, direction, skills, *, hours=4, beginner=True, capacity=1, second=False,
            responsibilities="完成本轮资料记录"):
    now = datetime.now(timezone.utc)
    role = {"name":"规则联调岗位","capacity":capacity,"min_hours":hours,"accepts_beginners":beginner,
            "prerequisites":"理解岗位的基本工作方法","responsibilities":responsibilities,"required_skills":skills}
    roles = [role,dict(role,name="备选岗位")] if second else [role]
    draft = request(owner,"POST","/projects",201,json={
        "title":"规则匹配联调项目","category":"课程项目","direction":direction,"goal":"验证规则结果",
        "expected_output":"复核记录","starts_at":(now+timedelta(days=3)).isoformat(),
        "ends_at":(now+timedelta(days=40)).isoformat(),"deadline":(now+timedelta(days=2)).isoformat(),
        "roles":roles,
    })
    request(owner,"POST",f"/projects/{draft['id']}/publish")
    return draft


def test_coverage_finds_a_group_missed_by_the_first_greedy_candidates():
    needed = set("abcdef")
    candidates = [
        {"application_id": i, "user_id": i, "role_id": 1, "skill_set": set("abcd")}
        for i in range(1, 9)
    ] + [
        {"application_id": 9, "user_id": 9, "role_id": 1, "skill_set": set("abe")},
        {"application_id": 10, "user_id": 10, "role_id": 2, "skill_set": set("cdf")},
    ]
    slots = {1: 1, 2: 1}
    assert all(unseen for _, unseen in matching.greedy_groups(candidates, needed, slots).values())
    groups, limited = matching.build_groups(candidates, needed, slots)
    assert not limited and groups == matching.build_groups(list(reversed(candidates)), needed, slots)[0]
    assert groups[0]["feasible"] and len(groups) <= 3
    assert {c["application_id"] for c in groups[0]["candidates"]} == {9, 10}


def test_coverage_keeps_constraints_and_discloses_search_limits(monkeypatch):
    needed = {"sql", "git"}
    candidates = [
        {"application_id": 1, "user_id": 25, "role_id": 1, "skill_set": {"sql"}},
        {"application_id": 2, "user_id": 25, "role_id": 2, "skill_set": {"git"}},
    ]
    groups, limited = matching.build_groups(candidates, needed, {1: 1, 2: 1})
    assert not limited and groups and all(not group["feasible"] for group in groups)
    assert all(len(group["candidates"]) == 1 for group in groups)
    monkeypatch.setattr(matching, "GROUP_SEARCH_LIMIT", 1)
    assert matching.build_groups(candidates, needed, {1: 1, 2: 1}) == (groups, True)


def test_rule_matching_reproducible_and_excludes_unavailable_roles():
    owner, student, stranger = account(), account(), account()
    token = secrets.token_hex(5)
    direction, learned, missing = f"dir-{token}", f"skill-{token}", f"gap-{token}"
    save_profile(student,[learned.upper()],direction)
    almost = project(owner,direction,[learned,missing,learned.upper()],second=True)
    ideal = project(owner,direction,[learned])
    expensive = project(owner,direction,[learned],hours=6)
    experienced = project(owner,direction,[learned],beginner=False)
    paused = project(owner,direction,[learned])
    request(owner,"POST",f"/projects/{paused['id']}/recruitment-status",json={"status":"paused"})
    expired = project(owner,direction,[learned])
    removed = project(owner,direction,[learned])
    with engine.begin() as conn:
        conn.execute(text("UPDATE projects SET deadline=now()-interval '1 second' WHERE id=:p"),{"p":expired["id"]})
        conn.execute(text("UPDATE projects SET hidden_at=now() WHERE id=:p"),{"p":removed["id"]})
    full = project(owner,direction,[learned])
    join(owner,stranger,full["id"],full["roles"][0]["id"])

    assert request(owner,"POST","/recommendations/rules",422,json={})["code"] == "AVAILABILITY_REQUIRED"
    query = {"beginners":True,"directions":[direction,direction.upper()]}
    result = request(student,"POST","/recommendations/rules",json=query)
    assert result == request(student,"POST","/recommendations/rules",json=query)
    items = result["items"]
    first, second = items[:2]
    assert [first["project_id"],second["project_id"]] == [ideal["id"],almost["id"]]
    assert second["role_id"] == almost["roles"][0]["id"]
    assert second["matched_skills"] == [learned] and second["missing_skills"] == [missing]
    assert float(first["score"]) == 1 and float(second["score"]) == .65
    blocked = {role["id"] for role in [expensive,experienced,paused,expired,removed,full]}
    assert not blocked.intersection(item["project_id"] for item in items)

    admin = administrator()
    draft = request(owner,"POST","/articles",201,json=dict(article_input("规则匹配入门经验"),direction=direction))
    assert request(student,"POST","/recommendations/rules",json=query)["items"][0]["preparation_articles"] == []
    version_path = f"/article-versions/{draft['id']}"
    request(owner,"POST",version_path+"/submit")
    request(admin,"POST",version_path+"/review",json={"decision":"publish","note":"已核对作者授权"})
    guides = request(student,"POST","/recommendations/rules",json=query)["items"][0]["preparation_articles"]
    assert [guide["id"] for guide in guides] == [draft["article_id"]]
    request(admin,"POST",f"/admin/articles/{draft['article_id']}/hide",204)
    assert request(student,"POST","/recommendations/rules",json=query)["items"][0]["preparation_articles"] == []

    submit(student,ideal["id"],ideal["roles"][0]["id"])
    remaining = request(student,"POST","/recommendations/rules",json=query)["items"]
    assert ideal["id"] not in {item["project_id"] for item in remaining}

    project(owner,"other-"+direction,[learned])
    request(student,"POST","/auth/logout",204)
    student.cookies.clear()
    preview = dict(query,skills=[learned],limit_directions=True)
    request(student,"POST","/recommendations/preview",422,json=preview)
    public = request(student,"POST","/recommendations/preview",json=dict(preview,weekly_hours=4))["items"]
    assert [item["project_id"] for item in public] == [ideal["id"],almost["id"]]
    assert public[1]["matched_skills"] == [learned] and public[1]["missing_skills"] == [missing]


def test_flexible_matching_shows_low_scoring_roles_with_time_and_direction_gaps():
    owner, student = account(), account()
    token = secrets.token_hex(5)
    direction, skill = f"flex-{token}", f"skill-{token}"
    related = project(owner, direction, [skill], hours=4)
    nearby = project(owner, f"other-{token}", [skill], hours=1)
    paused = project(owner, direction, [skill], hours=1)
    request(owner, "POST", f"/projects/{paused['id']}/recruitment-status", json={"status": "paused"})
    query = {"flexible": True, "directions": [direction], "skills": [skill], "weekly_hours": .5}
    for path in ("/recommendations/preview", "/recommendations/rules"):
        result = request(student, "POST", path, json=query)
        assert result["method"] == "recommendation-points-v1" and result["low_confidence"]
        items = result["items"]
        assert [item["project_id"] for item in items[:2]] == [related["id"], nearby["id"]]
        assert items[0]["time_points"] == -17.5 and items[0]["direction_points"] == 20
        assert items[1]["time_points"] == -2.5 and items[1]["direction_points"] == 0
        assert paused["id"] not in {item["project_id"] for item in items}
        assert items[0]["ranking_score"] == pytest.approx(32.5 / 75)
        strict = request(student, "POST", path, json={**query, "limit_hours": True})
        assert all(item["min_hours"] <= .5 for item in strict["items"])
        unspecified = request(student, "POST", path, json={**query, "weekly_hours": None})
        assert unspecified["weekly_hours"] is None and unspecified["method"] == "recommendation-points-v1"
        item = unspecified["items"][0]
        assert item["project_id"] == related["id"] and item["ranking_score"] == 1.0
        assert "time_points" not in item


def test_ordered_preferences_explain_fallbacks_and_respect_time_caps(monkeypatch):
    monkeypatch.delenv("TONGYAN_TEST_LIVE_HTTP", raising=False)
    owner, student = account(), account()
    direction = f"ordered-{secrets.token_hex(5)}"
    high_hours = project(owner, direction, ["Python"], hours=6, responsibilities="参加计算机视觉项目")
    alternative = project(owner, direction, [], responsibilities="嵌入式调试与数据采集")
    general = project(owner, direction, [])
    queries = [
        ("At most 4 hours per week. I prefer Python projects, but embedded systems are also fine.",
         [], "embedded systems", "Python"),
        ("I know Python and have 4 hours per week. I prefer computer vision, but data collection is also fine.",
         ["Python"], "data collection", "computer vision"),
        ("我每周可用四小时，首选计算机视觉，数据采集也可以。",
         [], "数据采集", "计算机视觉"),
    ]
    base = dict(directions=[direction], limit_directions=True, weekly_hours=4, flexible=True, limit_hours=True)

    def check(path, primary=None, semantic=False):
        for description, skills, backup_label, preferred_label in queries:
            result = request(student, "POST", path, json=dict(base, description=description, skills=skills))
            items = result["items"]
            assert high_hours["id"] not in {item["project_id"] for item in items}
            assert general["id"] in {item["project_id"] for item in items}
            if primary:
                assert items[0]["project_id"] == primary["id"]
                assert items[0]["preference_rank"] == 2 and items[0]["matched_preference"] == preferred_label
            if semantic:
                assert items[0]["semantic_score"] < items[1]["semantic_score"]
            backup = items[bool(primary)]
            assert backup["project_id"] == alternative["id"] and backup["matched_preference"] == backup_label
            assert backup["preference_rank"] == 1 and backup["matched_skills"] == []

    for path in ("/recommendations/preview", "/recommendations/rules"):
        check(path)
    primary = project(owner, direction, ["Python"], responsibilities="参与计算机视觉项目")
    for path in ("/recommendations/preview", "/recommendations/rules"):
        check(path, primary)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "local-test-key")
    with monkeypatch.context() as no_index:
        no_index.setattr(matching, "vector_installed", lambda db: False)
        no_index.setattr(matching, "semantic_scores",
                         lambda *args: {primary["roles"][0]["id"]: 0.0, alternative["roles"][0]["id"]: 1.0})
        check("/recommendations/semantic", primary, semantic=True)

    with engine.begin() as db:
        available = db.execute(text("SELECT EXISTS(SELECT 1 FROM pg_available_extensions WHERE name='vector')")).scalar_one()
        if not available:
            return
        db.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    vector = [1.] + [0.] * 255
    other = [0., 1.] + [0.] * 254
    monkeypatch.setattr(recruitment_index, "embed_texts", lambda key, owner, texts: [
        vector if "嵌入式调试与数据采集" in value else other for value in texts
    ])
    with Session(engine) as db:
        assert recruitment_index.build_role_index(db, "local-test-key", 30) >= 3
    monkeypatch.setattr(matching, "embed_texts", lambda *args: [vector])
    check("/recommendations/semantic", primary, semantic=True)


def test_semantic_matching_reranks_only_eligible_roles(monkeypatch):
    # Run against the in-process API so the provider substitute receives its requests.
    monkeypatch.delenv("TONGYAN_TEST_LIVE_HTTP", raising=False)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "local-test-key")
    monkeypatch.setattr(matching, "vector_installed", lambda db: True)
    owner, student = account(), account()
    direction = "semantic-" + secrets.token_hex(5)
    for _ in range(3):
        project(owner, direction, ["Python"])
    semantic = project(owner, direction, ["Python", "Git"])
    unreachable = project(owner, direction, ["Python"], hours=12)
    with engine.begin() as db:
        db.execute(text("""INSERT INTO recruitment_role_vectors(role_id,project_id,revision,embedding)
            VALUES (:role,:project,:revision,CAST(:embedding AS real[]))"""), {
            "role": unreachable["roles"][0]["id"], "project": unreachable["id"],
            "revision": unreachable["recruitment_revision"], "embedding": [1.] + [0.] * 255,
        })
    query = {"skills": ["Python", "account@example.invalid"], "directions": [direction],
             "weekly_hours": 4, "limit_directions": True}
    base = request(student, "POST", "/recommendations/rules", json=query)
    base_ids = [item["project_id"] for item in base["items"]]
    assert base["model_available"] and len(base_ids) == 3 and semantic["id"] not in base_ids

    calls = 0

    class Provider:
        def __init__(self, host, timeout):
            assert host == "dashscope.aliyuncs.com" and timeout == 6

        def request(self, method, path, body, headers):
            assert (method, path) == ("POST", "/compatible-mode/v1/embeddings")
            assert headers["Authorization"] == "Bearer local-test-key"
            payload = json.loads(body)
            assert payload["model"] == "text-embedding-v4" and payload["dimensions"] == 256
            texts = payload["input"]
            assert len(texts) == 5 and "Python" in texts[0] and "account@example.invalid" not in texts[0]
            assert "修复受损照片" in texts[0] and "interest@example.invalid" not in texts[0]
            assert sum("Git" in text for text in texts[1:]) == 1

        def getresponse(self):
            nonlocal calls
            calls += 1
            if calls == 3:
                request(owner, "POST", f"/projects/{semantic['id']}/recruitment-status", json={"status": "paused"})
            entries = [{"index": index, "embedding": coords + [0] * 254}
                       for index, coords in enumerate(([1, 0], [0, 1], [0, 1], [0, 1], [1, 0]))]
            response = BytesIO(json.dumps({"data": list(reversed(entries))}).encode())
            response.status = 503 if calls == 2 else 200
            return response

        def close(self):
            pass

    monkeypatch.setattr(model_gateway, "HTTPSConnection", Provider)
    path = "/recommendations/semantic"
    query = dict(query, interests=["修复受损照片", "interest@example.invalid"])
    with TestClient(app, base_url=ORIGIN, headers={"origin": ORIGIN}) as guest:
        request(guest, "POST", path, 401, json=query)
    request(student, "POST", path, 403, headers={"x-csrf-token": ""}, json=query)
    ranked = request(student, "POST", path, json=query)
    assert ranked["method"] == matching.SEMANTIC_VERSION
    first = ranked["items"][0]
    assert first["project_id"] == semantic["id"] and first["semantic_similarity"] == 1
    assert first["role_id"] == semantic["roles"][0]["id"]
    assert first["semantic_score"] > float(first["score"])
    assert unreachable["id"] not in {item["project_id"] for item in ranked["items"]}
    assert request(student, "POST", path, json=query)["items"] == base["items"]
    refreshed = request(student, "POST", path, json=query)
    assert [item["project_id"] for item in refreshed["items"]] == base_ids
    assert calls == 3


def test_role_index_retries_and_discards_revised_and_hidden_vectors(monkeypatch):
    from test_recruitment_revision import revision

    owner = account()
    admin = administrator()
    draft = project(owner, "ai", ["Python"])
    role_id = draft["roles"][0]["id"]
    path = f"/projects/{draft['id']}"
    monkeypatch.setattr(recruitment_index, "BATCH_SIZE", 1)
    monkeypatch.setattr(recruitment_index, "embed_texts", lambda *args: [])

    with Session(engine) as db:
        def make_ready():
            db.execute(text("UPDATE recruitment_index_jobs SET ready_at='epoch' WHERE role_id=:id"), {"id": role_id})
            db.commit()

        make_ready()
        assert recruitment_index.build_role_index(db, "local-test-key", 1) == 0
        assert db.execute(text("""SELECT attempts,ready_at>now(),lease_token IS NULL
            FROM recruitment_index_jobs WHERE role_id=:id"""), {"id": role_id}).one() == (1, True, True)
        make_ready()
        token = uuid4()
        projects, roles = recruitment_index.claim_batch(db, token)
        assert projects == [draft["id"]] and roles[0]["role_id"] == role_id

        terms = revision(draft)
        terms["roles"][0]["name"] = "图像修复新岗位"
        terms["roles"][0]["responsibilities"] = "核对图像样本，联系人 owner@example.invalid"
        changed = request(owner, "PUT", path+"/recruitment", json=terms)
        vector = [1.] + [0.] * 255
        assert recruitment_index.finish_batch(db, token, projects, {role_id: vector}) == 0
        make_ready()

        def embed(key, account, inputs):
            assert len(inputs) == 1 and "图像修复新岗位" in inputs[0]
            assert "owner@example.invalid" not in inputs[0]
            return [vector]

        monkeypatch.setattr(recruitment_index, "embed_texts", embed)
        assert recruitment_index.build_role_index(db, "local-test-key", 1) == 1
        assert db.execute(text("SELECT revision FROM recruitment_role_vectors WHERE role_id=:id"),
                          {"id": role_id}).scalar_one() == changed["recruitment_revision"]
        db.commit()
        request(admin, "POST", f"/admin{path}/hide", 204)
        assert db.execute(text("""SELECT EXISTS(SELECT 1 FROM recruitment_role_vectors WHERE role_id=:id),
            EXISTS(SELECT 1 FROM recruitment_index_jobs WHERE role_id=:id)"""), {"id": role_id}).one() == (False, False)


def test_pgvector_recalls_roles_outside_rule_shortlist_and_rechecks_capacity(monkeypatch):
    from test_recruitment_revision import revision

    with engine.begin() as conn:
        available = conn.execute(text("SELECT EXISTS(SELECT 1 FROM pg_available_extensions WHERE name='vector')"))
        if not available.scalar_one():
            pytest.skip("requires the PostgreSQL pgvector extension")
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    monkeypatch.delenv("TONGYAN_TEST_LIVE_HTTP", raising=False)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "local-test-key")
    owner, student, teammate = account(), account(), account()
    direction = "indexed-" + secrets.token_hex(5)
    for _ in range(matching.MAX_CANDIDATES + 1):
        project(owner, direction, ["Python"])
    target = project(owner, direction, ["Python", "OpenCV"], second=True)
    target_id = target["id"]
    role_id = target["roles"][1]["id"]
    terms = revision(target)
    marker = "去除扫描照片划痕"
    terms["roles"][1]["responsibilities"] = marker
    request(owner, "PUT", f"/projects/{target_id}/recruitment", json=terms)
    excessive = project(owner, direction, ["Python", marker], hours=12)
    criteria = {"skills": ["Python"], "directions": [direction], "weekly_hours": 4, "limit_directions": True}

    vector = [1.] + [0.] * 255
    other_vector = [0., 1.] + [0.] * 254
    monkeypatch.setattr(recruitment_index, "embed_texts", lambda key, owner, texts: [
        vector if marker in item else other_vector for item in texts
    ])
    with Session(engine) as db:
        shortlist = matching.rank_roles(db, skills=criteria["skills"], directions=[direction], hours=4,
                                        beginners=False, limit_directions=True, limit=matching.MAX_CANDIDATES)
        assert target_id not in {item["project_id"] for item in shortlist}
        assert recruitment_index.build_role_index(db, "local-test-key", 30) >= len(shortlist) + 3
        assert db.execute(text("SELECT EXISTS(SELECT 1 FROM recruitment_role_vectors WHERE role_id=:id)"),
                          {"id": role_id}).scalar_one()

    calls = []

    def embedding(key, user_id, texts):
        calls.append(texts)
        assert len(texts) == 1 and "修补老照片" in texts[0]
        assert "student@example.invalid" not in texts[0]
        if len(calls) == 2:
            join(owner, teammate, target_id, role_id)
        return [vector]

    monkeypatch.setattr(matching, "embed_texts", embedding)
    path = "/recommendations/semantic"
    query = dict(criteria, interests=["修补老照片"])
    first = request(student, "POST", path, json=query)
    assert first["method"] == matching.INDEX_VERSION
    assert first["items"][0]["project_id"] == target_id and first["items"][0]["role_id"] == role_id
    assert all(item["project_id"] != excessive["id"] for item in first["items"])
    assert len({item["project_id"] for item in first["items"]}) == len(first["items"]) == 3
    refreshed = request(student, "POST", path, json=query)
    assert role_id not in {item["role_id"] for item in refreshed["items"]}
    assert len(calls) == 2
    flexible = request(student, "POST", path, json=dict(criteria, flexible=True, weekly_hours=1,
        description="修补老照片，比如去除划痕和补全缺损。我的邮箱是 student@example.invalid"))
    assert flexible["method"] == "recommendation-points-v1-semantic" and flexible["low_confidence"]
    assert flexible["items"] and all(item["time_points"] < 0 for item in flexible["items"])
    assert role_id not in {item["role_id"] for item in flexible["items"]}


def test_ai_match_intent_extracts_grounded_editable_criteria(monkeypatch):
    monkeypatch.delenv("TONGYAN_TEST_LIVE_HTTP", raising=False)
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    student = account()
    save_profile(student, ["HTML"], "web", hours=4)
    profile = request(student, "GET", "/me/profile")
    description = ("我用过 ＳｖｅｌｔｅＫｉｔ，不会 Python，想学 Rust。想做受损照片的修复，欢迎新手的团队优先。"
                   "每月只有六小时。联系方式 student@example.invalid，学号 832401228。")
    query = {"description": description}
    path = "/recommendations/interpret"
    with TestClient(app, base_url=ORIGIN, headers={"origin": ORIGIN}) as guest:
        request(guest, "POST", path, 401, json=query)
    request(student, "POST", path, 403, json=query, headers={"x-csrf-token": ""})
    assert request(student, "POST", path, 503, json=query)["code"] == "MATCH_MODEL_DISABLED"
    monkeypatch.setenv("DASHSCOPE_API_KEY", "local-test-key")

    def extract(key, user_id, prompt, context, max_tokens):
        assert set(context) == {"description"}
        assert "SvelteKit" in context["description"]
        assert "student@example.invalid" not in context["description"]
        assert "832401228" not in context["description"]
        assert "HTML" not in context["description"]
        return {
            "skills": [{"name": "SvelteKit", "evidence": "用过 SvelteKit"},
                       {"name": "Python", "evidence": "不会 Python"},
                       {"name": "Rust", "evidence": "Rust"},
                       {"name": "Git", "evidence": "了解 Git"},
                       {"name": "Kit", "evidence": "用过 SvelteKit"}],
            "directions": [{"direction": "ai", "evidence": "受损照片的修复"},
                           {"direction": "hardware", "evidence": "单片机"}],
            "interests": ["受损照片的修复", "校队图像增强"],
            "beginner_evidence": "欢迎新手的团队优先",
        }

    monkeypatch.setattr(matching_intent, "structured_chat", extract)
    assert request(student, "POST", path, json=query) == {
        "skills": ["SvelteKit"], "directions": ["ai"], "interests": ["受损照片的修复"], "beginners": True,
    }
    assert request(student, "GET", "/me/profile") == profile
    monkeypatch.setattr(matching_intent, "structured_chat", lambda *args, **kwargs: {})
    assert request(student, "POST", path, 502, json=query)["code"] == "MATCH_MODEL_UNAVAILABLE"


def test_coverage_uses_project_scoped_candidates_and_role_capacity():
    owner, a, b, mid, outsider = [account() for _ in range(5)]
    save_profile(owner,["Python"],"ai")
    target = project(owner,"ai",["Python","SQL","Review"],capacity=1)
    path = f"/projects/{target['id']}/coverage"
    role = target["roles"][0]["id"]
    other = project(owner,"ai",["Review"])
    save_profile(outsider,["Review"],"ai")
    submit(outsider,other["id"],other["roles"][0]["id"])
    save_profile(a,["SQL"],"ai")
    a_app = submit(a,target["id"],role)
    save_profile(b,["Review"],"ai")
    b_app = submit(b,target["id"],role)
    request(a,"GET",path,404)
    partial = request(owner,"GET",path)
    assert partial["covered_skills"] == ["python"]
    assert partial["missing_skills"] == ["review","sql"]
    assert all(not group["feasible"] and len(group["candidates"])==1 for group in partial["groups"])
    assert {c["application_id"] for group in partial["groups"] for c in group["candidates"]} == {a_app["id"],b_app["id"]}
    save_profile(mid,["Review","SQL"],"ai")
    middle = submit(mid,target["id"],role)
    suggested = request(owner,"GET",path)["groups"][0]
    assert suggested["feasible"] and [c["application_id"] for c in suggested["candidates"]] == [middle["id"]]
    proposal = invite(owner,middle)
    with engine.begin() as conn:
        conn.execute(text("UPDATE invitations SET expires_at=now()-interval '1 second' WHERE id=:id"),
                     {"id":proposal["id"]})
    assert all(not group["feasible"] for group in request(owner,"GET",path)["groups"])
    chosen = invite(owner,a_app)
    request(a,"POST",f"/invitations/{chosen['id']}/accept")
    final = request(owner,"GET",path)
    assert final["covered_skills"] == ["python","sql"] and final["missing_skills"] == ["review"]
    assert final["roles"][0]["remaining_capacity"] == 0 and final["groups"] == []


def test_coverage_explanation_links_only_current_project_evidence(monkeypatch):
    monkeypatch.delenv("TONGYAN_TEST_LIVE_HTTP", raising=False)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "local-test-key")
    owner, a, b, outsider = [account() for _ in range(4)]
    target = project(owner, "ai", ["SQL", "Git", "Review"], capacity=3)
    role = target["roles"][0]["id"]
    other = project(owner, "ai", ["Review"])
    save_profile(a, ["SQL", "student@example.invalid"], "ai")
    save_profile(b, ["Git"], "ai")
    save_profile(outsider, ["Review"], "ai")
    app_a = submit(a, target["id"], role)
    app_b = submit(b, target["id"], role)
    submit(outsider, other["id"], other["roles"][0]["id"])
    path = f"/projects/{target['id']}/coverage"
    baseline = request(owner, "GET", path)
    assert baseline["model_available"] and not baseline["groups"][0]["feasible"]
    calls = 0

    def provider(key, user_id, prompt, context, max_tokens):
        nonlocal calls
        calls += 1
        assert "student@example.invalid" not in json.dumps(context)
        group = context["groups"]["G1"]
        names = {value: ref for ref, value in group["skills"].items()}
        assert set(names) == {"git", "review", "sql"}
        assert len(group["candidates"]) == 2
        highlights = [
            {"candidate": alias, "skill": evidence["skills"][0], "check": "sample"}
            for alias, evidence in group["candidates"].items()
        ]
        if calls == 2:
            highlights[0]["skill"] = names["review"]
        if calls == 3:
            request(b, "POST", f"/applications/{app_b['id']}/withdraw")
        return {"groups": [{"ref": "G1", "highlights": highlights, "next_gap": names["review"]}]}

    monkeypatch.setattr(coverage_model, "structured_chat", provider)
    action = path + "/explanation"
    request(a, "POST", action, 404)
    request(owner, "POST", action, 403, headers={"x-csrf-token": ""})
    result = request(owner, "POST", action)
    assert result["coverage"] == baseline and not result["changed"]
    explanation, = result["explanations"]
    assert {(item["application_id"], item["skill"]) for item in explanation["highlights"]} == {
        (app_a["id"], "sql"), (app_b["id"], "git"),
    }
    assert explanation["role_ids"] == [role] and explanation["next_gap"] == "review"
    invalid = request(owner, "POST", action)
    assert invalid["explanations"] == [] and invalid["coverage"] == baseline
    changed = request(owner, "POST", action)
    assert changed["changed"] and changed["explanations"] == []
    assert all(app_b["id"] not in {item["application_id"] for item in group["candidates"]}
               for group in changed["coverage"]["groups"])
    assert changed["coverage"]["roles"][0]["remaining_capacity"] == 3
