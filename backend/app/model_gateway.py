"""Shared DashScope transport and limits for interactive AI features."""
import json
import os
import re
from collections import deque
from http.client import HTTPException as TransportError, HTTPSConnection
from threading import BoundedSemaphore, Lock
from time import monotonic

from fastapi import HTTPException


SLOTS = BoundedSemaphore(2)
RATE_LOCK = Lock()
RECENT_CALLS: deque[tuple[float, int]] = deque()
REDACTION = "[…]"
CONTACT = re.compile(r"https?://\S+|[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?<!\d)\d{8,}(?!\d)", re.I)


def model_key() -> str:
    return os.environ.get("DASHSCOPE_API_KEY", "").strip()


def redact(text: str) -> str:
    return CONTACT.sub(REDACTION, text)


def claim_call(user_id: int) -> bool:
    # The pilot service runs a single API worker.
    with RATE_LOCK:
        now = monotonic()
        while RECENT_CALLS and RECENT_CALLS[0][0] <= now - 60:
            RECENT_CALLS.popleft()
        if len(RECENT_CALLS) >= 512 or sum(uid == user_id for _, uid in RECENT_CALLS) >= 6:
            return False
        RECENT_CALLS.append((now, user_id))
        return True


def request_model(key: str, user_id: int | None, endpoint: str, payload: dict, response_limit: int) -> dict:
    if not SLOTS.acquire(blocking=False):
        raise HTTPException(429, "AI 服务繁忙，请稍后重试")
    try:
        if user_id is not None and not claim_call(user_id):
            raise HTTPException(429, "AI 请求过于频繁，请稍后重试")
        connection = HTTPSConnection("dashscope.aliyuncs.com", timeout=6)
        try:
            body = json.dumps(payload, ensure_ascii=False).encode()
            connection.request("POST", f"/compatible-mode/v1/{endpoint}", body=body, headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {key}",
            })
            response = connection.getresponse()
            if response.status != 200:
                return {}
            data = response.read(response_limit + 1)
            result = json.loads(data) if len(data) <= response_limit else None
            return result if isinstance(result, dict) else {}
        except (OSError, TransportError, ValueError):
            return {}
        finally:
            connection.close()
    finally:
        SLOTS.release()


def structured_chat(key: str, user_id: int, prompt: str, context: dict, max_tokens: int) -> dict:
    response = request_model(key, user_id, "chat/completions", {
        "model": "qwen-plus",
        "enable_thinking": False,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
        ],
    }, 65_536)
    try:
        choice = response["choices"][0]
        result = json.loads(choice["message"]["content"]) if choice["finish_reason"] == "stop" else None
        return result if isinstance(result, dict) else {}
    except (ValueError, TypeError, KeyError, IndexError):
        return {}
