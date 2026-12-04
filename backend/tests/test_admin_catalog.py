"""Check administration permissions and the effects of reversible moderation."""
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import text

from app import ai_usage
from test_content_moderation import administrator, article_input, project_input
from test_recruitment_revision import revision
from test_w2 import ORIGIN, account, app, engine
from test_w3 import project, request
from app.recruitment import RecruitmentError


def test_account_suspension_revokes_existing_sessions_and_protects_admins():
    admin = administrator()
    member, credentials = account(return_credentials=True)
    guest = TestClient(app, base_url=ORIGIN)
    for area in ("users", "projects", "articles"):
        request(guest, "GET", f"/admin/{area}", 401)
        request(member, "GET", f"/admin/{area}", 403)

    records = request(admin, "GET", "/admin/users", params={"q": credentials["username"]})["items"]
    target, = records
    assert set(target) == {"id", "username", "is_admin", "suspended_at", "display_name", "state",
                           "ai_limit", "ai_daily_limit", "ai_used"}
    assert target["state"] == "active"
    path = f"/admin/users/{target['id']}/status"
    request(member, "PUT", path, 403, json={"suspended": True})
    request(admin, "PUT", path, 403, json={"suspended": True}, headers={"x-csrf-token": "invalid"})
    request(admin, "PUT", path, 422, json={"suspended": "false"})
    request(admin, "PUT", path, 204, json={"suspended": True})
    request(admin, "PUT", path, 204, json={"suspended": True})
    request(member, "GET", "/auth/me", 401)
    request(member, "POST", "/auth/login", 401, json=credentials)
    found = request(admin, "GET", "/admin/users", params={"q": target["id"], "status": "suspended"})["items"]
    assert len(found) == 1 and found[0]["suspended_at"]

    request(admin, "PUT", path, 204, json={"suspended": False})
    request(member, "GET", "/auth/me", 401)
    request(member, "POST", "/auth/login", json=credentials)

    admin_name = request(admin, "GET", "/auth/me")["username"]
    protected, = request(admin, "GET", "/admin/users", params={"q": admin_name, "status": "admin"})["items"]
    request(admin, "PUT", f"/admin/users/{protected['id']}/status", 409, json={"suspended": True})
    audit = request(admin, "GET", "/admin/audit")["items"]
    assert [entry["action"] for entry in audit if entry["object_type"] == "user" and entry["object_id"] == target["id"]] == [
        "account_reactivated", "account_suspended",
    ]


def test_admin_lists_preview_hide_and_restore_existing_content():
    admin, owner = administrator(), account()
    pid, role_id = project(owner)
    project_path = f"/projects/{pid}"
    project_detail = request(admin, "GET", "/admin" + project_path)
    assert role_id in [role["id"] for role in project_detail["roles"]]
    request(owner, "GET", "/admin" + project_path, 403)
    request(owner, "POST", "/admin" + project_path + "/hide", 403)
    request(admin, "POST", "/admin" + project_path + "/hide", 204)
    request(owner, "GET", project_path, 404)
    hidden, = request(admin, "GET", "/admin/projects", params={"q": pid, "status": "hidden"})["items"]
    assert hidden["state"] == "hidden" and hidden["recruitment_state"] == "published"
    request(owner, "POST", "/admin" + project_path + "/restore", 403)
    request(admin, "POST", "/admin" + project_path + "/restore", 204)
    request(owner, "GET", project_path)

    draft = article_input("管理员预览与恢复测试文章")
    created = request(owner, "POST", "/articles", 201, json=draft)
    article_path = f"/articles/{created['article_id']}"
    admin_path = "/admin" + article_path
    request(owner, "GET", admin_path, 403)
    request(owner, "GET", article_path, 404)
    version_path = f"/article-versions/{created['id']}"
    request(owner, "POST", version_path + "/submit")
    review, = request(admin, "GET", "/admin/articles", params={"q": created["article_id"], "status": "in_review"})["items"]
    assert review["pending_version_id"] == created["id"] and "body" not in review
    detail = request(admin, "GET", admin_path)
    assert detail["versions"][0]["body"] == draft["body"]
    request(admin, "POST", version_path + "/review", json={"decision": "publish", "note": "核对测试内容"})
    request(admin, "POST", admin_path + "/hide", 204)
    request(owner, "GET", article_path, 404)
    request(admin, "POST", admin_path + "/restore", 204)
    assert request(owner, "GET", article_path)["title"] == draft["title"]
    assert request(admin, "GET", admin_path)["published_version_id"] == created["id"]


def test_edit_account_and_apply_quota_to_real_charges(monkeypatch):
    monkeypatch.delenv("TONGYAN_TEST_LIVE_HTTP", raising=False)
    monkeypatch.setattr(ai_usage, "DAILY_LIMIT", 6)
    admin = administrator()
    member, credentials = account(return_credentials=True)
    name = credentials["username"]
    item, = request(admin, "GET", "/admin/users", params={"q": name})["items"]
    pid = item["id"]
    path = f"/admin/users/{pid}"
    detail = request(admin, "GET", path)
    assert detail["profile"] is None and detail["ai_default"] == 6
    profile = {"display_name": "编辑后的名字", "skills": ["Python"], "interest": "人工智能",
               "weekly_hours": 4, "contact": "test-contact", "share_contact": True}
    edited = {"username": name + "x", "expected_username": name, "profile_updated_at": None, "profile": profile}
    request(member, "PUT", path, 403, json=edited)
    request(admin, "PUT", path, 204, json=edited)
    request(admin, "PUT", path, 409, json=edited)
    assert request(member, "GET", "/auth/me")["username"] == name + "x"
    saved = request(member, "GET", "/me/profile")
    assert saved["display_name"] == profile["display_name"] and not saved["share_contact"]

    quota_path = path + "/ai-quota"
    change = {"daily_limit": 2, "expected_limit": None}
    request(member, "PUT", quota_path, 403, json=change)
    request(admin, "PUT", quota_path, 204, json=change)
    request(admin, "PUT", quota_path, 409, json=change)
    assert request(member, "GET", "/auth/ai-quota")["limit"] == 2
    ai_usage.charge_request(pid)
    ai_usage.charge_request(pid)
    with pytest.raises(RecruitmentError) as exhausted:
        ai_usage.charge_request(pid)
    assert exhausted.value.status_code == 429
    reset = {"daily_limit": 0, "expected_limit": 2, "used": 0,
             "expected_used": 1, "usage_date": detail["usage_date"]}
    request(admin, "PUT", quota_path, 409, json=reset)
    request(admin, "PUT", quota_path, 204, json=dict(reset, expected_used=2))
    with pytest.raises(RecruitmentError) as disabled:
        ai_usage.charge_request(pid)
    assert disabled.value.status_code == 429
    assert request(member, "GET", "/auth/ai-quota")["used"] == 0
    request(admin, "PUT", quota_path, 204, json={"daily_limit": None, "expected_limit": 0})
    assert request(member, "GET", "/auth/ai-quota")["limit"] == 6


def test_edited_projects_use_recruitment_revisions_and_preserve_draft_publication():
    admin, owner = administrator(), account()
    draft = request(owner, "POST", "/projects", 201, json=project_input(None))
    public = f"/projects/{draft['id']}"
    path = "/admin" + public
    before = request(admin, "GET", path)
    edit = dict(revision(before), expected_status="draft", status="draft", draft_token=before["draft_token"],
                title="管理员修订后的项目名称")
    request(owner, "PUT", path, 403, json=edit)
    request(admin, "PUT", path, 204, json=edit)
    request(admin, "PUT", path, 409, json=edit)
    assert request(admin, "GET", path)["recruitment_revision"] == 1
    request(owner, "POST", public + "/publish")
    published = request(admin, "GET", path)
    update = dict(revision(published), expected_status="published", status="paused", summary=None)
    update["roles"][0]["is_open"] = False
    request(admin, "PUT", path, 204, json=update)
    updated = request(owner, "GET", public)
    assert updated["recruitment_revision"] == 2 and updated["status"] == "paused"
    assert updated["roles"][0]["id"] == draft["roles"][0]["id"] and not updated["roles"][0]["is_open"]
    history = request(owner, "GET", public + "/recruitment/history")
    assert {item["revision"] for item in history["items"]} == {1, 2}


def test_edit_article_saves_draft_and_publishes_new_searchable_revision():
    admin, owner = administrator(), account()
    initial = article_input("经验库管理员编辑的原始文稿")
    created = request(owner, "POST", "/articles", 201, json=initial)
    entry = f"/article-versions/{created['id']}"
    request(owner, "POST", entry + "/submit")
    request(admin, "POST", entry + "/review", json={"decision": "publish", "note": "初版"})
    pid = created["article_id"]
    path = f"/admin/articles/{pid}"
    detail = request(admin, "GET", path)
    modified = dict(initial, title="经验库管理员编辑的修订文稿")
    edit = {"content": modified, "version_id": created["id"],
            "latest_version_id": created["id"], "published_version_id": created["id"],
            "version_updated_at": detail["versions"][0]["updated_at"], "decision": "draft"}
    request(owner, "PUT", path, 403, json=edit)
    request(admin, "PUT", path, 204, json=edit)
    request(admin, "PUT", path, 409, json=edit)
    assert request(owner, "GET", f"/articles/{pid}")["title"] == initial["title"]
    updated = request(admin, "GET", path)
    latest = updated["versions"][0]
    request(admin, "PUT", path, 204, json=dict(edit, version_id=latest["id"], latest_version_id=latest["id"],
                                               version_updated_at=latest["updated_at"], decision="publish"))
    new = request(owner, "GET", f"/articles/{pid}")
    assert new["title"] == modified["title"] and new["revision"] == 3
    assert request(owner, "GET", f"/me/article-versions/{created['id']}")["title"] == initial["title"]
    with engine.connect() as connection:
        assert connection.execute(text("""SELECT count(*) FROM knowledge_index_jobs j
            JOIN article_versions v ON v.id=j.version_id WHERE v.article_id=:id AND v.revision=3"""),
            {"id": pid}).scalar_one() == 1
