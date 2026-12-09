from collections import deque
from io import BytesIO
from threading import BoundedSemaphore

import pytest
from fastapi import HTTPException

from app import model_gateway as gateway


@pytest.fixture(autouse=True)
def isolated_limits(monkeypatch):
    monkeypatch.setattr(gateway, "SLOTS", BoundedSemaphore(2))
    monkeypatch.setattr(gateway, "RECENT_RUNS", deque())
    monkeypatch.setattr(gateway, "charge_request", lambda user_id: None)


class Provider:
    def __init__(self, *args, **kwargs):
        pass

    def request(self, *args, **kwargs):
        pass

    def getresponse(self):
        response = BytesIO(b'{"ok":true}')
        response.status = 200
        return response

    def close(self):
        pass


def test_account_quota_is_shared_and_counts_workflows(monkeypatch):
    clock = [0.]
    monkeypatch.setattr(gateway, "monotonic", lambda: clock[0])
    monkeypatch.setattr(gateway, "HTTPSConnection", Provider)
    for _ in range(6):
        run = gateway.ModelRun()
        run.start(1)
        try:
            assert gateway.request_model("test", run, "embeddings", {}, 100) == {"ok": True}
            assert gateway.request_model("test", run, "chat/completions", {}, 100) == {"ok": True}
        finally:
            run.close()

    with pytest.raises(HTTPException) as rejected:
        gateway.request_model("test", 1, "chat/completions", {}, 100)
    assert rejected.value.status_code == 429
    assert gateway.request_model("test", 2, "chat/completions", {}, 100) == {"ok": True}
    clock[0] = 60.
    assert gateway.request_model("test", 1, "chat/completions", {}, 100) == {"ok": True}


def test_closed_workflow_keeps_slot_until_transport_finishes(monkeypatch):
    monkeypatch.setattr(gateway, "HTTPSConnection", Provider)
    active, disconnecting = gateway.ModelRun(), gateway.ModelRun()
    active.start(1)
    disconnecting.start(2)
    try:
        with disconnecting.transport():
            disconnecting.close()
            with pytest.raises(HTTPException) as rejected:
                gateway.request_model("test", 3, "embeddings", {}, 100)
            assert rejected.value.status_code == 429
        assert gateway.request_model("test", 3, "embeddings", {}, 100) == {"ok": True}
        with pytest.raises(RuntimeError):
            gateway.request_model("test", disconnecting, "chat/completions", {}, 100)
    finally:
        active.close()
        disconnecting.close()


def test_provider_read_consumes_the_shared_timeout(monkeypatch):
    clock = [0.]
    monkeypatch.setattr(gateway, "monotonic", lambda: clock[0])

    class SlowResponse(BytesIO):
        def read1(self, size):
            clock[0] += 4
            return super().read1(size)

    class SlowProvider(Provider):
        def getresponse(self):
            response = SlowResponse(b'{"ok":true}')
            response.status = 200
            return response

    monkeypatch.setattr(gateway, "HTTPSConnection", SlowProvider)
    run = gateway.ModelRun()
    run.start(1, timeout=10)
    try:
        assert gateway.request_model("test", run, "embeddings", {}, 100) == {"ok": True}
        with pytest.raises(HTTPException) as timed_out:
            gateway.request_model("test", run, "chat/completions", {}, 100)
        assert timed_out.value.status_code == 504
    finally:
        run.close()
