"""Check administration permissions and the effects of reversible moderation."""
from fastapi.testclient import TestClient

from test_content_moderation import administrator, article_input
from test_w2 import ORIGIN, PREFIX, account, app
from test_w3 import project, request


def test_account_suspension_revokes_existing_sessions_and_protects_admins():
    admin = administrator()
    member, credentials = account(return_credentials=True)
    guest = TestClient(app, base_url=ORIGIN)
    for area in ("users", "projects", "articles"):
        request(guest, "GET", f"/admin/{area}", 401)
        request(member, "GET", f"/admin/{area}", 403)

    records = request(admin, "GET", "/admin/users", params={"q": credentials["username"]})["items"]
    target, = records
    assert set(target) == {"id", "username", "is_admin", "suspended_at", "display_name", "state"}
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
