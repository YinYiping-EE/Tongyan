"""Test the W3 workflows against migrated PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from secrets import token_hex
from threading import Barrier

from sqlalchemy import text

from test_w2 import PREFIX, account, engine, scenario


def request(client, method, path, status=200, **kwargs):
    response = client.request(method, PREFIX + path, **kwargs)
    assert response.status_code == status, response.text
    return response.json() if response.content else None


def project(owner, *, direction=None, first_role_only=False):
    sample = scenario.build_scenario(datetime.now(timezone.utc))["projects"][0]
    data = {k: v for k, v in sample.items() if k not in {"id", "status", "owner_id", "roles"}}
    data["roles"] = [{k: v for k, v in role.items() if k != "id"} for role in sample["roles"]]
    if direction is not None:
        data["direction"] = direction
    if first_role_only:
        data["roles"] = data["roles"][:1]
    saved = request(owner, "POST", "/projects", 201, json=data)
    request(owner, "POST", f"/projects/{saved['id']}/publish")
    return saved["id"], saved["roles"][0]["id"]


def profile(student):
    return request(student, "PUT", "/me/profile", json={
        "display_name": "联调学生", "skills": ["Python"], "interest": "ai", "weekly_hours": 4,
    })


def application_data(role_id):
    return {"role_id": role_id, "intent": "我熟悉基础列表与循环，愿意每周投入四小时整理图像并参与标注复核。", "weekly_hours": 4}


def submit(student, project_id, role_id):
    return request(student, "POST", f"/projects/{project_id}/applications", 201, json=application_data(role_id))


def invite(owner, application):
    return request(owner, "POST", f"/applications/{application['id']}/invite")


def test_profile_bookmark_and_team_formation():
    owner, (student, creds), outsider = account(), account(return_credentials=True), account()
    project_id, role_id = project(owner)
    path = f"/projects/{project_id}"
    assert request(student, "GET", "/me/profile") is None
    assert request(student, "POST", path+"/applications", 409,
                   json=application_data(role_id))["code"] == "PROFILE_REQUIRED"
    profile(student)
    for _ in range(2):
        request(student, "PUT", f"/me/favorites/{project_id}", 204)
    request(student, "POST", "/auth/logout", 204)
    student.cookies.clear()
    session = request(student, "POST", "/auth/login", json=creds)
    student.headers["x-csrf-token"] = session["csrf"]
    assert [item["project_id"] for item in request(student, "GET", "/me/favorites")["items"]] == [project_id]
    assert request(outsider, "GET", "/me/favorites")["items"] == []

    applied = submit(student, project_id, role_id)
    repeat = request(student, "POST", path+"/applications", json=application_data(role_id))
    assert repeat["id"] == applied["id"]
    assert request(student, "GET", "/me/applications")["items"][0]["status"] == "pending_review"
    assert request(owner, "GET", path+"/applications")["items"][0]["profile_snapshot"]["skills"] == ["Python"]
    reviews = request(owner, "GET", "/me/action-items")["reviews"]
    assert [(item["project_id"], item["first_application_id"], item["pending_count"]) for item in reviews] == [
        (project_id, applied["id"], 1),
    ]
    assert request(outsider, "GET", "/me/action-items") == {"invitations": [], "reviews": [], "tasks": []}
    request(outsider, "GET", path+"/applications", 404)
    request(outsider, "POST", f"/applications/{applied['id']}/invite", 404)
    request(student, "GET", path+"/team", 404)
    invitation = invite(owner, applied)
    assert invite(owner, applied)["id"] == invitation["id"]
    owner_actions = request(owner, "GET", "/me/action-items")
    assert owner_actions["invitations"] == owner_actions["reviews"] == []
    student_invitations = request(student, "GET", "/me/action-items")["invitations"]
    assert [item["id"] for item in student_invitations] == [invitation["id"]]
    assert request(student, "GET", path)["roles"][0]["remaining_capacity"] == 1
    assert request(student, "GET", "/me/applications")["items"][0]["status"] == "awaiting_confirmation"
    accept = f"/invitations/{invitation['id']}/accept"
    request(outsider, "POST", accept, 404)
    joined = request(student, "POST", accept)
    assert request(student, "POST", accept)["membership"]["id"] == joined["membership"]["id"]
    assert request(student, "GET", "/me/action-items")["invitations"] == []
    assert request(student, "GET", "/me/applications")["items"][0]["status"] == "joined"
    joined_team = request(student, "GET", "/me/teams")["items"][0]
    assert (joined_team["project_id"], joined_team["role_name"], joined_team["is_owner"]) == (project_id, "样本标注", False)
    owner_team = request(owner, "GET", "/me/teams")["items"][0]
    assert (owner_team["project_id"], owner_team["role_name"], owner_team["is_owner"]) == (project_id, None, True)
    assert request(outsider, "GET", "/me/teams")["items"] == []
    assert len(request(student, "GET", path+"/team")["members"]) == 2
    roles = request(student, "GET", path)["roles"]
    assert [role["remaining_capacity"] for role in roles] == [0, 1]
    request(student, "DELETE", f"/me/favorites/{project_id}", 204)
    assert request(student, "GET", "/me/favorites")["items"] == []

    request(student, "POST", path + "/team/leave")
    assert request(student, "POST", accept, 409)["code"] == "MEMBERSHIP_ENDED"
    newer = submit(student, project_id, role_id)
    second = invite(owner, newer)
    request(student, "POST", f"/invitations/{second['id']}/accept")
    for client, endpoint in ((student, "/me/applications"), (owner, path + "/applications")):
        history = request(client, "GET", endpoint)["items"]
        assert [(item["id"], item["status"], item["membership_active"]) for item in history] == [
            (newer["id"], "joined", True), (applied["id"], "joined", False),
        ]


def test_last_place_concurrent():
    owner = account()
    students = [account(), account()]
    project_id, role_id = project(owner)
    invitations = []
    for student in students:
        profile(student)
        invitations.append(invite(owner, submit(student, project_id, role_id)))
    barrier = Barrier(2)

    def race(index):
        barrier.wait(timeout=10)
        return students[index].post(PREFIX + f"/invitations/{invitations[index]['id']}/accept")

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(race, range(2)))
    assert sorted(response.status_code for response in responses) == [200, 409]
    assert next(r for r in responses if r.status_code == 409).json()["code"] == "ROLE_FULL"
    team = request(owner, "GET", f"/projects/{project_id}/team")
    assert sum(member["role_id"] == role_id for member in team["members"]) == 1
    assert sorted(a["status"] for a in request(owner, "GET", f"/projects/{project_id}/applications")["items"]) == [
        "awaiting_confirmation", "joined",
    ]
    directory = request(owner, "GET", "/projects", params={"direction": "ai", "beginners": True, "max_hours": 4})
    assert project_id not in {item["id"] for item in directory["items"]}
    all_statuses = request(owner, "GET", "/projects", params={"status": "all", "direction": "ai",
                                                             "beginners": True, "max_hours": 4})
    partial = next(item for item in all_statuses["items"] if item["id"] == project_id)
    assert partial["recruitment_status"] == "published"
    assert [role["remaining_capacity"] for role in partial["roles"]] == [0]


def test_invitation_confirmation_deadline_follows_recruitment():
    owner, student = account(), account()
    project_id, role_id = project(owner, first_role_only=True)
    profile(student)
    application = submit(student, project_id, role_id)
    assert application["confirmation_deadline"] is None

    for days in (1, 7):
        deadline = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=days)
        with engine.begin() as connection:
            connection.execute(text("UPDATE projects SET deadline=:deadline WHERE id=:id"),
                               {"id": project_id, "deadline": deadline})
        invitation = invite(owner, application)
        expires_at = datetime.fromisoformat(invitation["expires_at"])
        expected = min(deadline, expires_at)
        in_workspace, = request(student, "GET", "/me/action-items")["invitations"]
        listed, = request(student, "GET", "/me/applications")["items"]
        assert datetime.fromisoformat(invitation["confirmation_deadline"]) == expected
        assert datetime.fromisoformat(in_workspace["confirmation_deadline"]) == expected
        assert datetime.fromisoformat(listed["confirmation_deadline"]) == expected


def test_project_status_matches_directory_detail_and_bookmark():
    owner, student = account(), account()
    direction = "status-" + token_hex(5)
    project_id, role_id = project(owner, direction=direction, first_role_only=True)
    path = f"/projects/{project_id}"
    profile(student)
    request(student, "PUT", f"/me/favorites/{project_id}", 204)

    def assert_status(status, stored_status="published"):
        detail = request(student, "GET", path)
        assert detail["status"] == stored_status
        assert detail["recruitment_status"] == status
        answer = request(student, "POST", "/knowledge/search", json={
            "question": "这个项目还有名额吗？", "project_id": project_id,
        })
        assert answer["kind"] == "recruitment" and answer["project"]["recruitment_status"] == status
        assert answer["project"]["deadline"] == detail["deadline"]
        assert [r["remaining_capacity"] for r in answer["project"]["roles"]] == [
            r["remaining_capacity"] for r in detail["roles"]
        ]
        for status_filter in ("all", status):
            listed = request(student, "GET", "/projects", params={"direction": direction, "status": status_filter})["items"]
            assert [(item["id"], item["recruitment_status"]) for item in listed] == [(project_id, status)]
        assert request(student, "GET", "/me/favorites")["items"][0]["status"] == status

    assert_status("published")
    answer = request(student, "POST", "/knowledge/search", json={"question": "还剩几个名额？", "context_project_id": project_id})
    assert answer["project"]["roles"][0]["remaining_capacity"] == 1
    request(owner, "POST", path+"/recruitment-status", json={"status": "paused"})
    assert_status("paused", "paused")
    request(owner, "POST", path+"/recruitment-status", json={"status": "published"})
    invitation = invite(owner, submit(student, project_id, role_id))
    request(student, "POST", f"/invitations/{invitation['id']}/accept")
    assert_status("full")
    updated = request(student, "POST", "/knowledge/search", json={"question": "还剩几个名额？", "context_project_id": project_id})
    assert updated["project"]["roles"][0]["remaining_capacity"] == 0
    assert request(student, "GET", "/projects", params={"direction": direction})["items"] == []
    with engine.begin() as conn:
        conn.execute(text("UPDATE projects SET deadline=clock_timestamp() WHERE id=:p"), {"p": project_id})
    assert_status("closed")
    request(owner, "POST", path+"/recruitment-status", json={"status": "ended"})
    assert_status("ended", "ended")


def test_expiry_rejection_withdrawal_and_paused_recruitment():
    owner, student = account(), account()
    profile(student)
    project_id, role_id = project(owner)
    path = f"/projects/{project_id}"
    withdrawal = submit(student, project_id, role_id)
    request(student, "POST", f"/applications/{withdrawal['id']}/withdraw")
    rejection = submit(student, project_id, role_id)
    request(owner, "POST", f"/applications/{rejection['id']}/reject", json={"reason": "本轮方向不一致"})
    declined = invite(owner, submit(student, project_id, role_id))
    request(student, "POST", f"/invitations/{declined['id']}/decline", json={"reason": "时间冲突"})
    invited_application = submit(student, project_id, role_id)
    withdrawn_invitation = invite(owner, invited_application)
    withdraw_path = f"/applications/{invited_application['id']}/withdraw"
    request(owner, "POST", withdraw_path, 404)
    request(owner, "POST", path+"/recruitment-status", json={"status": "paused"})
    assert request(student, "POST", withdraw_path)["status"] == "withdrawn"
    assert request(student, "POST", withdraw_path)["status"] == "withdrawn"
    owner_entries = request(owner, "GET", path+"/applications")["items"]
    assert (owner_entries[0]["id"], owner_entries[0]["status"]) == (invited_application["id"], "withdrawn")
    assert request(student, "POST", f"/invitations/{withdrawn_invitation['id']}/accept", 409)["code"] == "APPLICATION_STATE"
    request(owner, "POST", path+"/recruitment-status", json={"status": "published"})
    old = invite(owner, submit(student, project_id, role_id))
    with engine.begin() as conn:
        conn.execute(text("UPDATE invitations SET expires_at=clock_timestamp()-interval '1 minute' WHERE id=:i"),
                     {"i": old["id"]})
    assert request(student, "GET", "/me/applications")["items"][0]["status"] == "expired"
    assert request(student, "POST", f"/invitations/{old['id']}/accept", 409)["code"] == "INVITATION_EXPIRED"
    assert request(student, "POST", f"/applications/{old['application_id']}/withdraw", 409)["code"] == "INVITATION_EXPIRED"
    fresh = invite(owner, submit(student, project_id, role_id))
    request(student, "PUT", f"/me/favorites/{project_id}", 204)
    request(owner, "POST", path+"/recruitment-status", json={"status": "paused"})
    assert request(student, "POST", f"/invitations/{fresh['id']}/accept", 409)["code"] == "RECRUITMENT_CLOSED"
    assert request(student, "GET", "/me/favorites")["items"][0]["status"] == "paused"
    assert request(student, "GET", "/me/teams")["items"] == []
    with engine.begin() as conn:
        conn.execute(text("UPDATE projects SET hidden_at=clock_timestamp() WHERE id=:p"), {"p": project_id})
    saved = request(student, "GET", "/me/favorites")["items"][0]
    assert saved["status"] == "unavailable" and saved["title"] is None
    request(student, "GET", path, 404)


def test_withdraw_and_accept_invitation_cannot_both_succeed():
    owner, student = account(), account()
    profile(student)
    project_id, role_id = project(owner, first_role_only=True)
    application = submit(student, project_id, role_id)
    invitation = invite(owner, application)
    barrier = Barrier(2)

    def post(path):
        barrier.wait(timeout=10)
        return student.post(PREFIX + path)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(post, (f"/applications/{application['id']}/withdraw",
                                       f"/invitations/{invitation['id']}/accept")))
    assert sorted(result.status_code for result in results) == [200, 409]
    assert next(result for result in results if result.status_code == 409).json()["code"] == "APPLICATION_STATE"
    final_status = next(result for result in results if result.status_code == 200).json()["status"]
    assert request(student, "GET", "/me/applications")["items"][0]["status"] == final_status
    assert request(owner, "GET", f"/projects/{project_id}/applications")["items"][0]["status"] == final_status
    assert len(request(student, "GET", "/me/teams")["items"]) == int(final_status == "joined")
    with engine.connect() as conn:
        responded = conn.execute(text("SELECT responded_at FROM invitations WHERE id=:i"), {"i": invitation["id"]}).scalar_one()
    assert responded is not None
