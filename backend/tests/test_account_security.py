from secrets import token_hex

import httpx
from fastapi.testclient import TestClient

from test_team_workspace import join
from test_w2 import ORIGIN, PREFIX, account, app
from test_w3 import project, request


def test_change_password_revokes_sessions_and_preserves_account_data():
    owner, (student, creds) = account(), account(return_credentials=True)
    project_id, role_id = project(owner)
    join(owner, student, project_id, role_id)
    request(student, "PUT", f"/me/favorites/{project_id}", 204)
    paths = ("/me/profile", "/me/favorites", "/me/applications", "/me/teams")
    before = {path: request(student, "GET", path) for path in paths}
    payload = {"current_password": creds["password"], "new_password": token_hex(16) + "x1"}
    client_args = {"base_url": ORIGIN, "headers": {"origin": ORIGIN}}
    other_device = (TestClient(app, **client_args) if isinstance(student, TestClient)
                    else httpx.Client(**client_args, trust_env=False))

    with other_device as device:
        request(device, "POST", "/auth/password", 401, json=payload)
        request(device, "POST", "/auth/login", json=creds)
        request(student, "POST", "/auth/password", 403, json=payload, headers={"origin": "https://example.invalid"})
        request(student, "POST", "/auth/password", 403, json=payload, headers={"x-csrf-token": ""})
        request(student, "POST", "/auth/password", 422, json=dict(payload, new_password="letters"))
        error = request(student, "POST", "/auth/password", 400,
                        json=dict(payload, current_password="WrongPassword123"))
        assert "WrongPassword123" not in str(error) and payload["new_password"] not in str(error)
        request(student, "GET", "/auth/me")
        request(device, "GET", "/auth/me")

        prior_cookie = student.cookies.get("tongyan_session")
        request(student, "POST", "/auth/password", 204, json=payload)
        assert student.cookies.get("tongyan_session") is None
        request(student, "GET", "/auth/me", 401, headers={"Cookie": f"tongyan_session={prior_cookie}"})
        request(device, "GET", "/auth/me", 401)
        request(device, "POST", "/auth/login", 401, json=creds)
        session = request(device, "POST", "/auth/login", json=dict(creds, password=payload["new_password"]))
        assert session["username"] == creds["username"]
        assert {path: request(device, "GET", path) for path in paths} == before
