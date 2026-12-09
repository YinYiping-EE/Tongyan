"""Verify the HTTPS pilot release, optionally exercising an isolated recruitment flow."""
import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import ssl
from urllib.parse import quote, urlsplit
from zipfile import BadZipFile, ZipFile

import httpx

API = "/tongyan-pilot/api/v1"
SITE = "/tongyan-pilot"
PAGE_MODULES = {
    "": "live-home.js", "projects.html": "catalog.js", "profile.html": "live-workspace.js",
    "workspace.html": "live-workspace.js", "publish.html": "live-publish.js", "apply.html": "live-apply.js",
    "team.html": "live-team.js", "clubs.html": "live-content.js", "library.html": "live-content.js",
    "feedback.html": "live-feedback.js", "manage.html": "live-manage.js", "match.html": "live-match.js",
    "guide.html": "live-guide.js", "admin.html": "live-admin.js", "competitions.html": "competitions.js",
    "competition.html": "competitions.js",
}
SHARED_ROUTES = ("/", "/api/health", "/scriptchisel/", "/tongyan/")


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
    data = client.get(f"{SITE}/competitions-data.json")
    assert data.status_code == 200 and "application/json" in data.headers["content-type"]
    assert client.get(SITE+"/missing-script.js").status_code == 404


def check_shared_routes(client):
    for path in SHARED_ROUTES:
        response = client.get(path)
        if response.status_code != 200:
            raise RuntimeError(f"{path}: shared route returned {response.status_code}")


def call(client, method, path, status=200, **options):
    response = client.request(method, API+path, **options)
    if response.status_code != status:
        raise RuntimeError(f"{method} {path}: expected {status}, received {response.status_code}")
    return response


def check_release_files(client, archive):
    with ZipFile(archive) as package:
        manifest = json.loads(package.read("manifest.json"))
    if not isinstance(manifest, dict) or manifest.get("kind") != "live-catalog":
        raise ValueError("Expected a live-catalog release archive.")
    files = manifest.get("files")
    required = (set(PAGE_MODULES) - {""}) | {"index.html", *PAGE_MODULES.values(), "competitions-data.json", "competitions.css"}
    if not isinstance(files, dict) or not required <= files.keys():
        raise ValueError("The release manifest does not include all pilot pages and modules.")
    for name, expected in files.items():
        path = PurePosixPath(name)
        if (path.is_absolute() or path.as_posix() != name or ".." in path.parts or "\\" in name
                or not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected)):
            raise ValueError("Invalid public release path or SHA-256.")
        response = client.get(SITE+"/"+quote(name))
        if response.status_code != 200:
            raise RuntimeError(f"{name}: expected 200, received {response.status_code}")
        if sha256(response.content).hexdigest() != expected:
            raise RuntimeError(f"{name}: served SHA-256 does not match the release manifest")
    return len(files)


def check_deployment(options, expected_schema=None, site_archive=None, check_shared=False):
    with httpx.Client(**options) as client:
        if check_shared:
            check_shared_routes(client)
        check_site(client)
        missing_api = call(client, "GET", "/missing-endpoint", 404)
        assert "application/json" in missing_api.headers["content-type"]
        signup_page = client.get(SITE+"/workspace.html", params={"mode": "register"})
        if signup_page.status_code != 200 or "www-authenticate" in signup_page.headers:
            raise RuntimeError("The registration page is not available without a browser login.")
        health = call(client,"GET","/health").json()
        if not isinstance(health, dict) or health.get("ready") is not True or not health.get("schema"):
            raise RuntimeError("The pilot API is not ready or did not report a schema.")
        if expected_schema and health["schema"] != expected_schema:
            raise RuntimeError(f"Expected schema {expected_schema}, received {health['schema']}")
        redirect = call(client,"GET","/health/",307).headers["location"]
        if urlsplit(redirect).path != API+"/health":
            raise RuntimeError("The canonical health redirect left the pilot API path.")
        call(client, "GET", "/projects")
        for path in ("/auth/me", "/me/profile", "/me/teams", "/admin/feedback",
                     "/admin/users", "/admin/projects", "/admin/articles"):
            guest = call(client, "GET", path, 401)
            if "application/json" not in guest.headers["content-type"] or "www-authenticate" in guest.headers:
                raise RuntimeError(f"{path}: expected the application to reject an anonymous session.")
        count = check_release_files(client, site_archive) if site_archive else None
    return health["schema"], count


def check_maintenance(options, site_archive, check_shared):
    with httpx.Client(**options) as client:
        if check_shared:
            check_shared_routes(client)
        check_site(client)
        # POST to an unregistered endpoint to check the gate without attempting a business mutation.
        for method, path in (("GET", "/health"), ("POST", "/missing-endpoint")):
            response = call(client, method, path, 503)
            payload = response.json()
            if (not isinstance(payload, dict) or payload.get("code") != "PILOT_MAINTENANCE"
                    or not response.headers.get("retry-after", "").isdigit()
                    or "no-store" not in response.headers.get("cache-control", "")
                    or "application/json" not in response.headers.get("content-type", "")):
                raise RuntimeError(f"{method} {path}: incomplete maintenance response")
        return check_release_files(client, site_archive) if site_archive else None


def signup(client, code, name):
    username = name + secrets.token_hex(5)
    password = secrets.token_urlsafe(22) + "a1"
    fields = {"username":username,"password":password}
    call(client, "POST", "/auth/register", 422, json=fields)
    call(client, "POST", "/auth/register", 400, json=dict(fields, invite_code=secrets.token_urlsafe(24)))
    call(client,"POST","/auth/register",201,json=dict(fields,invite_code=code))
    call(client, "POST", "/auth/register", 400, json=dict(fields, username=name + secrets.token_hex(5), invite_code=code))
    login = call(client,"POST","/auth/login",json=fields)
    client.headers["X-CSRF-Token"] = login.json()["csrf"]
    cookie = next((item for item in client.cookies.jar if item.name=="tongyan_session"),None)
    assert cookie is not None and cookie.secure and cookie.path==API
    cookie_params = login.headers["set-cookie"].lower()
    assert "httponly" in cookie_params and "samesite=strict" in cookie_params
    assert call(client,"GET","/auth/me").json()["username"] == username


def exercise_recruitment(options):
    with httpx.Client(**options) as owner, httpx.Client(**options) as student:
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

    print("PASS: required single-use invitations, cookie scope, CSRF, two-account recruitment, logout")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin",help="HTTPS origin for the pilot")
    parser.add_argument("--ca",help="Optional CA certificate file for a local TLS rehearsal")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--read-only", action="store_true", help="Use only GET requests and skip the two-account test")
    mode.add_argument("--maintenance", action="store_true", help="Check that the API is paused while static pages remain usable")
    parser.add_argument("--expected-schema", help="Expected Alembic migration at the HTTPS endpoint")
    parser.add_argument("--site-archive", type=Path, help="Compare served files to this trusted live-catalog archive")
    parser.add_argument("--check-shared-routes", action="store_true", help="Also check the shared host's existing public routes")
    args = parser.parse_args()
    origin = args.origin.rstrip("/")
    address = urlsplit(origin)
    if (address.scheme!="https" or not address.netloc or address.path or address.query or address.fragment
            or address.username is not None or address.password is not None):
        parser.error("Provide an HTTPS origin without a path.")
    ca = ssl.create_default_context(cafile=args.ca) if args.ca else True
    if args.maintenance and args.expected_schema:
        parser.error("Verify the database schema at the loopback API while public maintenance is active.")
    variables = [] if args.read_only or args.maintenance else ["TONGYAN_SMOKE_OWNER_CODE", "TONGYAN_SMOKE_STUDENT_CODE"]
    missing = [name for name in variables if not os.environ.get(name)]
    if missing:
        parser.error("Missing environment variables: " + ", ".join(missing))
    options = {"base_url":origin,"verify":ca,"trust_env":False,"timeout":10,
               "headers":{"Origin":origin}}
    try:
        if args.maintenance:
            count = check_maintenance(options, args.site_archive, args.check_shared_routes)
            assets = f", {count} release file digests" if count is not None else ""
            shared = ", existing public routes" if args.check_shared_routes else ""
            print(f"PASS: pilot API maintenance, static pages available{assets}{shared}")
            return
        schema, count = check_deployment(options, args.expected_schema, args.site_archive, args.check_shared_routes)
        assets = f", {count} release file digests" if count is not None else ""
        shared = ", existing public routes" if args.check_shared_routes else ""
        print(f"PASS: pilot TLS, access, routes, readiness {schema}{assets}{shared}")
        if not args.read_only:
            exercise_recruitment(options)
    except (AssertionError, BadZipFile, KeyError, OSError, ValueError, RuntimeError, httpx.HTTPError) as error:
        parser.exit(1, f"Pilot verification failed: {error}\n")


if __name__ == "__main__":
    main()
