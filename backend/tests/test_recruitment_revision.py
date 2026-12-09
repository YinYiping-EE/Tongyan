from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from secrets import token_hex
from threading import Barrier

from test_w2 import PREFIX, account
from test_w3 import invite, profile, request, submit
from test_team_workspace import join, task_input


ROLE_FIELDS = (
    "id", "is_open", "name", "capacity", "min_hours", "accepts_beginners",
    "prerequisites", "responsibilities", "required_skills",
)
PROJECT_FIELDS = ("title","category","direction","goal","expected_output","starts_at","ends_at","deadline","club_id")


def time_after(days):
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()


def create(owner):
    role = {"name":"样本核对","capacity":2,"min_hours":4,"accepts_beginners":True,
            "prerequisites":"Python 基础","responsibilities":"核对标注样本","required_skills":["Python"]}
    draft = request(owner,"POST","/projects",201,json={
        "title":"课程样本核对小组","category":"课程项目","direction":"ai",
        "goal":"梳理标注规则","expected_output":"经过复核的样本表",
        "starts_at":time_after(3),"ends_at":time_after(40),"deadline":time_after(2),"roles":[role],
    })
    request(owner,"POST",f"/projects/{draft['id']}/publish")
    return draft


def revision(project):
    return {k:project[k] for k in PROJECT_FIELDS} | {
        "revision":project["recruitment_revision"],
        "roles":[{k:role[k] for k in ROLE_FIELDS} for role in project["roles"]],
    }


def test_owner_can_trace_recruitment_events_without_exposing_application_contents():
    owner, applicant, outsider = account(), account(), account()
    project = create(owner)
    path = f"/projects/{project['id']}"
    events = path + "/recruitment/events"
    profile(applicant)
    application = submit(applicant, project["id"], project["roles"][0]["id"])
    invitation = invite(owner, application)
    joined = request(applicant, "POST", f"/invitations/{invitation['id']}/accept")["membership"]
    request(applicant, "GET", events, 404)
    request(outsider, "GET", events, 404)
    request(owner, "POST", path + f"/team/members/{joined['id']}/remove")

    previous = submit(applicant, project["id"], project["roles"][0]["id"])
    invitation = invite(owner, previous)
    request(applicant, "POST", f"/invitations/{invitation['id']}/decline", json={"reason": "私人说明"})
    initial = request(owner, "GET", events)["items"]
    assert [entry["action"] for entry in reversed(initial)] == [
        "published", "applied", "awaiting_confirmation", "joined", "member_removed",
        "applied", "awaiting_confirmation", "invitation_declined",
    ]
    assert initial[0]["application_id"] == previous["id"] and initial[0]["actor_id"] == joined["user_id"]
    assert initial[3]["actor_id"] == project["owner_id"] and initial[3]["application_id"] == application["id"]
    assert set(initial[0]) == {"id", "action", "actor_id", "application_id", "created_at"}

    for _ in range(7):
        request(owner, "POST", path + "/recruitment-status", json={"status": "paused"})
        request(owner, "POST", path + "/recruitment-status", json={"status": "published"})
    first = request(owner, "GET", events)
    assert len(first["items"]) == 20 and first["items"][0]["action"] == "resumed"
    request(owner, "POST", path + "/recruitment-status", json={"status": "ended"})
    earlier = request(owner, "GET", events, params={"before": first["next_before"]})
    assert earlier["items"] == initial[-2:]
    assert earlier["next_before"] is None
    request(owner, "GET", events, 422, params={"before": 0})


def test_summary_is_searchable_and_preserved_in_revisions_and_copies():
    owner, reader = account(), account()
    original = create(owner)
    path = f"/projects/{original['id']}"
    summary = f"整理带噪声的语料 {token_hex(4)}"
    changed = request(owner, "PUT", path+"/recruitment", json=dict(revision(original), summary=summary))
    assert request(reader, "GET", path)["summary"] == summary
    assert request(reader, "GET", path)["goal"] == original["goal"]
    assert [p["id"] for p in request(reader, "GET", "/projects", params={"q": summary})["items"]] == [original["id"]]
    assert request(owner, "PUT", path+"/recruitment", json=revision(changed))["summary"] == summary
    history = request(owner, "GET", path+"/recruitment/history")["items"]
    assert [record["terms"]["summary"] for record in history] == [summary, summary, None]

    dates = {"starts_at": time_after(5), "ends_at": time_after(30), "deadline": time_after(4)}
    copied = request(owner, "POST", path+"/copy", 201, json=dates)
    assert copied["summary"] == summary
    draft_fields = {key: copied[key] for key in PROJECT_FIELDS}
    draft_fields["roles"] = [{key: role[key] for key in ROLE_FIELDS if key not in {"id", "is_open"}}
                             for role in copied["roles"]]
    assert request(owner, "PUT", f"/projects/{copied['id']}", json=draft_fields)["summary"] == summary


def test_terms_revision_rechecks_pending_invitation_and_preserves_history():
    owner, student, outsider = account(), account(), account()
    project = create(owner)
    path = f"/projects/{project['id']}"
    role_id = project["roles"][0]["id"]
    profile(student)
    app = submit(student,project["id"],role_id)
    invitation = invite(owner,app)
    assert invitation["recruitment_revision"] == 1
    revise = revision(project)
    revise["roles"][0]["prerequisites"] = "能核对 Python 表格和文本"
    revise["roles"][0]["min_hours"] = 5
    request(outsider,"PUT",path+"/recruitment",404,json=revise)
    changed = request(owner,"PUT",path+"/recruitment",json=revise)
    assert changed["roles"][0]["id"] == role_id and changed["recruitment_revision"] == 2
    assert request(owner,"PUT",path+"/recruitment",409,json=revise)["code"] == "RECRUITMENT_REVISION_CONFLICT"
    assert request(student,"GET","/me/applications")["items"][0]["recruitment_changed"]
    accept = f"/invitations/{invitation['id']}/accept"
    assert request(student,"POST",accept,409,json={"recruitment_revision":2})["code"] == "HOURS_TOO_LOW"

    revised = revision(changed)
    revised["roles"][0]["min_hours"] = 4
    current = request(owner,"PUT",path+"/recruitment",json=revised)
    assert current["recruitment_revision"] == 3
    assert request(student,"POST",accept,409)["code"] == "RECRUITMENT_CHANGED"
    assert request(student,"POST",accept,409,json={"recruitment_revision":2})["code"] == "RECRUITMENT_CHANGED"
    joined = request(student,"POST",accept,json={"recruitment_revision":3})
    assert joined["membership"]["accepted_recruitment_revision"] == 3
    assert request(student,"POST",accept)["membership"]["id"] == joined["membership"]["id"]
    history = request(owner,"GET",path+"/recruitment/history")["items"]
    assert [entry["revision"] for entry in history] == [3,2,1]
    assert history[1]["terms"]["roles"][0]["min_hours"] == 5


def test_capacity_editor_and_accept_serialize_at_the_same_project():
    owner, first, second = account(), account(), account()
    project = create(owner)
    path = f"/projects/{project['id']}"
    role_id = project["roles"][0]["id"]
    join(owner, first, project["id"], role_id)
    profile(second)
    invitation = invite(owner,submit(second,project["id"],role_id))
    payload = revision(project)
    payload["roles"][0]["capacity"] = 1
    barrier = Barrier(2)

    def revise():
        barrier.wait(timeout=10)
        return owner.put(PREFIX+path+"/recruitment",json=payload)

    def accept():
        barrier.wait(timeout=10)
        return second.post(PREFIX+f"/invitations/{invitation['id']}/accept")

    with ThreadPoolExecutor(max_workers=2) as pool:
        updated, accepted = (future.result() for future in (pool.submit(revise),pool.submit(accept)))
    if updated.status_code == 200:
        assert accepted.status_code == 409 and accepted.json()["code"] == "ROLE_FULL"
    else:
        assert updated.status_code == 409 and updated.json()["code"] == "CAPACITY_BELOW_MEMBERS"
        assert accepted.status_code == 200
    current = request(owner,"GET",path)["roles"][0]
    assert current["remaining_capacity"] == 0
    assert len(request(owner,"GET",path+"/team")["members"]) == current["capacity"] + 1


def test_close_role_search_status_and_copy_ended_project():
    owner = account()
    project = create(owner)
    path = f"/projects/{project['id']}"
    owner_member = request(owner,"GET",path+"/team")["members"][0]
    request(owner,"POST",path+"/tasks",201,json=task_input(owner_member["id"]))
    payload = revision(project)
    payload["ends_at"] = time_after(2.5)
    payload["starts_at"] = time_after(1)
    assert request(owner,"PUT",path+"/recruitment",409,json=payload)["code"] == "PROJECT_END_CONFLICT"
    payload = revision(project)
    payload["roles"][0]["is_open"] = False
    request(owner,"PUT",path+"/recruitment",json=payload)
    assert project["id"] not in {p["id"] for p in request(owner,"GET","/projects")["items"]}
    assert project["id"] in {p["id"] for p in request(owner,"GET","/projects",params={"status":"full"})["items"]}
    request(owner,"POST",path+"/recruitment-status",json={"status":"ended"})
    assert project["id"] in {p["id"] for p in request(owner,"GET","/projects",params={"status":"ended"})["items"]}
    request(owner,"POST",path+"/recruitment-status",409,json={"status":"published"})
    copied = request(owner,"POST",path+"/copy",201,json={
        "starts_at":time_after(5),"ends_at":time_after(30),"deadline":time_after(4),
    })
    assert copied["id"] != project["id"] and copied["status"] == "draft"
    assert copied["roles"][0]["id"] != project["roles"][0]["id"] and copied["roles"][0]["is_open"]
    request(owner,"GET",f"/projects/{copied['id']}",404)
