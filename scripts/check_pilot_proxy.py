"""Verify the HTTPS pilot route and a two-account recruitment flow."""
import argparse
from datetime import datetime, timedelta, timezone
import os
import secrets
import ssl
from urllib.parse import urlsplit

import httpx

API = "/tongyan-pilot/api/v1"
SITE = "/tongyan-pilot"
PAGE_MODULES = {
    "": "live-home.js", "projects.html": "catalog.js", "profile.html": "live-workspace.js",
    "workspace.html": "live-workspace.js", "publish.html": "live-publish.js", "apply.html": "live-apply.js",
    "team.html": "live-team.js", "clubs.html": "live-content.js", "library.html": "live-content.js",
    "feedback.html": "live-feedback.js", "manage.html": "live-manage.js", "match.html": "live-match.js",
    "guide.html": "live-guide.js",
}


def check_site(client):
    redirect = client.get(SITE, params={"lang": "en"})
    assert redirect.status_code == 308
    target = urlsplit(redirect.headers["location"])
    assert target.path == SITE+"/" and target.query == "lang=en"
    for name, marker in PAGE_MODULES.items():
        response = client.get(f"{SITE}/{name}")
        assert response.status_code == 200 and "text/html" in response.headers["content-type"], name or SITE
        assert marker in response.text and "no-store" in response.headers["cache-control"]
    for name in {*PAGE_MODULES.values(), "live-ui.js", "catalog-client.js"}:
        response = client.get(f"{SITE}/{name}")
        assert response.status_code == 200 and "javascript" in response.headers["content-type"], name
    assert client.get(SITE+"/missing-script.js").status_code == 404
    missing_api = client.get(API+"/missing-endpoint")
    assert missing_api.status_code == 404 and "application/json" in missing_api.headers["content-type"]


def call(client, method, path, status=200, **options):
    response = client.request(method, API+path, **options)
    if response.status_code != status:
        raise RuntimeError(f"{method} {path}: expected {status}, received {response.status_code}")
    return response


def signup(client, code, name):
    username = name + secrets.token_hex(5)
    password = secrets.token_urlsafe(22) + "a1"
    fields = {"username":username,"password":password}
    call(client,"POST","/auth/register",201,json=dict(fields,invite_code=code))
    login = call(client,"POST","/auth/login",json=fields)
    client.headers["X-CSRF-Token"] = login.json()["csrf"]
    cookie = next((item for item in client.cookies.jar if item.name=="tongyan_session"),None)
    assert cookie is not None and cookie.secure and cookie.path==API
    cookie_params = login.headers["set-cookie"].lower()
    assert "httponly" in cookie_params and "samesite=strict" in cookie_params
    assert call(client,"GET","/auth/me").json()["username"] == username


def run(origin, verify):
    basic = (os.environ["TONGYAN_SMOKE_BASIC_USER"],os.environ["TONGYAN_SMOKE_BASIC_PASSWORD"])
    with httpx.Client(base_url=origin,verify=verify,trust_env=False,timeout=10) as visitor:
        assert "basic" in call(visitor,"GET","/health",401).headers["www-authenticate"].lower()
        private_site = visitor.get(SITE+"/")
        assert private_site.status_code == 401 and "basic" in private_site.headers["www-authenticate"].lower()
    options = {"base_url":origin,"verify":verify,"trust_env":False,"timeout":10,
               "headers":{"Origin":origin},"auth":basic}
    with httpx.Client(**options) as owner, httpx.Client(**options) as student:
        check_site(owner)
        assert call(owner,"GET","/health").json()["ready"]
        # Canonical redirect stays inside the protected pilot prefix.
        redirect = call(owner,"GET","/health/",307).headers["location"]
        assert urlsplit(redirect).path == API+"/health"
        assert call(student,"GET","/auth/me",401)
        retired_session = os.environ.get("TONGYAN_SMOKE_RETIRED_SESSION")
        if retired_session:
            expired = call(student, "GET", "/auth/me", 401,
                           headers={"Cookie": f"tongyan_session={retired_session}"})
            assert expired.json()["message"] == "会话已结束"
            print("PASS: the recovered database rejected a pre-backup session")

        signup(owner,os.environ["TONGYAN_SMOKE_OWNER_CODE"],"pilotowner")
        signup(student,os.environ["TONGYAN_SMOKE_STUDENT_CODE"],"pilotstudent")
        now = datetime.now(timezone.utc)

        def at(days):
            return (now + timedelta(days=days)).isoformat(timespec="seconds")

        project = call(owner,"POST","/projects",201,json={
            "title":"代理验收图像样本整理","category":"学生科研","direction":"ai",
            "goal":"核对图像样本","expected_output":"复核后的样本表",
            "starts_at":at(3),"ends_at":at(21),"deadline":at(2),"roles":[{
                "name":"样本复核","capacity":1,"min_hours":4,"accepts_beginners":True,
                "prerequisites":"Python 基础","responsibilities":"核对样本编号","required_skills":["Python"],
            }],
        }).json()
        pid,role_id = project["id"],project["roles"][0]["id"]
        call(student,"GET",f"/projects/{pid}",404)
        call(owner,"POST",f"/projects/{pid}/publish")
        call(student,"PUT","/me/profile",json={"display_name":"试用学生","skills":["Python"],
            "interest":"ai","weekly_hours":4,"preferred_roles":["样本复核"]})
        recommendations = call(student,"POST","/recommendations/rules",json={"beginners":True}).json()["items"]
        assert any(entry["project_id"]==pid for entry in recommendations)
        call(student,"PUT",f"/me/favorites/{pid}",403,headers={"X-CSRF-Token":""})
        call(student,"PUT",f"/me/favorites/{pid}",204)
        application = call(student,"POST",f"/projects/{pid}/applications",201,json={
            "role_id":role_id,"weekly_hours":4,
            "intent":"我可以每周投入四小时，从整理编号和复核样本开始完成任务。",
        }).json()
        call(student,"GET",f"/projects/{pid}/team",404)
        invitation = call(owner,"POST",f"/applications/{application['id']}/invite").json()
        accepted = call(student,"POST",f"/invitations/{invitation['id']}/accept").json()
        assert accepted["status"]=="joined"
        members = call(student,"GET",f"/projects/{pid}/team").json()["members"]
        assert len(members)==2
        assert call(student,"GET",f"/projects/{pid}").json()["roles"][0]["remaining_capacity"]==0

        call(student,"POST","/auth/logout",204)
        assert not any(item.name=="tongyan_session" for item in student.cookies.jar)
        call(student,"GET","/auth/me",401)

    print("PASS: pilot TLS, static and API routes, access protection, redirects, cookie scope, CSRF, two-account recruitment, logout")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin",help="HTTPS origin for the isolated pilot")
    parser.add_argument("--ca",help="Optional CA certificate file for a local TLS rehearsal")
    args = parser.parse_args()
    origin = args.origin.rstrip("/")
    address = urlsplit(origin)
    if address.scheme!="https" or not address.netloc or address.path or address.query or address.fragment:
        parser.error("Provide an HTTPS origin without a path.")
    ca = ssl.create_default_context(cafile=args.ca) if args.ca else True
    run(origin,ca)


if __name__ == "__main__":
    main()
