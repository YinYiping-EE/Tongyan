"""Exercise the two guest paths together through the packaged API."""
from concurrent.futures import ThreadPoolExecutor
import os
import secrets

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import text

from test_w2 import ORIGIN, PREFIX, account, app, engine
from app.guest_search import COOKIE, digest


def guest():
    options = dict(base_url=ORIGIN, headers={"origin": ORIGIN, "user-agent": secrets.token_hex(12)})
    if os.environ.get("TONGYAN_TEST_LIVE_HTTP") == "1":
        return httpx.Client(**options, trust_env=False, timeout=12)
    return TestClient(app, **options)


def search(client, i):
    if i % 2:
        return client.post(PREFIX + "/knowledge/search", json={"question": "图像标注"})
    return client.post(PREFIX + "/recommendations/preview", json={"weekly_hours": 5})


def test_shared_guest_window_and_session():
    with guest() as c:
        first = search(c, 0)
        assert first.status_code == 200
        assert "httponly" in first.headers["set-cookie"].lower()
        token = c.cookies[COOKIE]
        for i in range(1, 10):
            assert search(c, i).status_code == 200
        for i in (10, 11):
            blocked = search(c, i)
            assert blocked.status_code == 429 and blocked.json()["code"] == "GUEST_SEARCH_LIMIT"
            assert 1 <= int(blocked.headers["retry-after"]) <= 1800
        c.cookies.clear()
        assert search(c, 0).status_code == 429
        c.cookies.set(COOKIE, token + "x")
        assert search(c, 1).status_code == 429
        key = digest("device:" + token.split(".")[0])
        with engine.begin() as db:
            db.execute(text("""UPDATE guest_search_events SET searched_at=now()-interval '31 minutes'
                WHERE ctid=(SELECT ctid FROM guest_search_events WHERE device=:d ORDER BY searched_at LIMIT 1)"""),
                {"d": key})
        c.cookies.set(COOKIE, token)
        assert search(c, 0).status_code == 200
        assert search(c, 1).status_code == 429
        signed = account()
        signed.cookies.set(COOKIE, token)
        assert search(signed, 1).status_code == 200
        assert search(signed, 0).status_code == 200


def test_concurrent_guest_requests():
    with guest() as c:
        assert search(c, 0).status_code == 200
        with ThreadPoolExecutor(max_workers=5) as workers:
            statuses = list(workers.map(lambda i: search(c, i).status_code, range(14)))
        assert statuses.count(200) == 9 and statuses.count(429) == 5
