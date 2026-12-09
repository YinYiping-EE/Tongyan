"""Shared DashScope transport and limits for interactive AI features."""
import json
import os
import re
from collections import deque
from contextlib import contextmanager
from http.client import HTTPException as TransportError, HTTPSConnection
from threading import BoundedSemaphore, Lock
from time import monotonic

from fastapi import HTTPException
from .ai_usage import charge_request


SLOTS = BoundedSemaphore(2)
RATE_LOCK = Lock()
RECENT_RUNS: deque[tuple[float, int]] = deque()
MODEL_TIMEOUT = 30
CHAT_MODEL = "qwen3.7-flash"
REDACTION = "[…]"
INLINE_SPACE = r"[\t \u00a0\u202f\u3000]"
PHONE_SEPARATOR = rf"(?:{INLINE_SPACE}|[-–—－])"
WECHAT = r"(?:wechat|ｗｅｃｈａｔ)"
QQ = r"[qｑ]{2}"
SOCIAL_BRAND = rf"(?:微信|{WECHAT}|{QQ})"
SOCIAL_ID_LABEL = rf"(?:微信{INLINE_SPACE}*号|{WECHAT}{INLINE_SPACE}+(?:id|ｉｄ)|{QQ}{INLINE_SPACE}*(?:号|群(?:号)?))"
ACCOUNT_CHARACTER = r"[a-zａ-ｚ0-9０-９_.＿-]"
CONTACT = re.compile(rf"""
    https?://\S+
    | (?<![\w.．+＋-])[\w.．+＋-]+[@＠][\w.．-]+[.．][a-zａ-ｚ]{{2,}}
    | (?<!\d)(?:(?:[+＋]|[0０]{{2}})?[8８][6６]{PHONE_SEPARATOR}*)?
        [1１][3-9３-９]\d{PHONE_SEPARATOR}*\d{{4}}{PHONE_SEPARATOR}*\d{{4}}(?!\d)
    | (?<!\d)(?:[（(][0０]\d{{2,3}}[）)]|[0０]\d{{2,3}}{PHONE_SEPARATOR}+)
        {PHONE_SEPARATOR}*\d{{3,4}}{PHONE_SEPARATOR}*\d{{4}}(?!\d)
    | (?<![a-zａ-ｚ])(?:
          (?:{SOCIAL_ID_LABEL}|{SOCIAL_BRAND}){INLINE_SPACE}*[:：=＝]{INLINE_SPACE}*(?:\r?\n{INLINE_SPACE}*)?
        | (?:{SOCIAL_ID_LABEL}|(?:联系(?:我)?|添加|加我){INLINE_SPACE}*{SOCIAL_BRAND}){INLINE_SPACE}+
        | {SOCIAL_BRAND}{INLINE_SPACE}+(?={ACCOUNT_CHARACTER}{{0,31}}[0-9０-９_＿])
      )
      [@＠]?[a-zａ-ｚ0-9０-９]{ACCOUNT_CHARACTER}{{3,31}}
    | (?<!\d)\d{{8,}}(?!\d)
""", re.IGNORECASE | re.VERBOSE)


def model_key() -> str:
    return os.environ.get("DASHSCOPE_API_KEY", "").strip()


def redact(text: str) -> str:
    return CONTACT.sub(REDACTION, text)


def claim_account_request(user_id: int) -> bool:
    # The pilot service runs a single API worker.
    with RATE_LOCK:
        now = monotonic()
        while RECENT_RUNS and RECENT_RUNS[0][0] <= now - 60:
            RECENT_RUNS.popleft()
        if len(RECENT_RUNS) >= 512 or sum(uid == user_id for _, uid in RECENT_RUNS) >= 6:
            return False
        RECENT_RUNS.append((now, user_id))
        return True


class ModelRun:
    """Reserve capacity once for an interactive operation or a background batch."""

    def __init__(self):
        self._lock = Lock()
        self._deadline: float | None = None
        self._in_flight = False
        self._closed = False

    def start(self, user_id: int | None, timeout: float = MODEL_TIMEOUT):
        with self._lock:
            if self._closed or self._deadline is not None:
                raise RuntimeError("The model run has already been started or closed.")
            if not SLOTS.acquire(blocking=False):
                raise HTTPException(429, "AI 服务繁忙，请稍后重试")
            if user_id is not None:
                try:
                    if not claim_account_request(user_id):
                        raise HTTPException(429, "AI 请求过于频繁，请稍后重试")
                    charge_request(user_id)
                except BaseException:
                    SLOTS.release()
                    raise
            self._deadline = monotonic() + timeout

    def remaining(self) -> float:
        if self._deadline is None:
            raise RuntimeError("Start the model run before calling the provider.")
        seconds = self._deadline - monotonic()
        if seconds <= 0:
            raise HTTPException(504, "AI 请求已超时，请重试")
        return seconds

    @contextmanager
    def transport(self):
        with self._lock:
            if self._closed or self._in_flight:
                raise RuntimeError("The model run cannot start another provider call.")
            self.remaining()
            self._in_flight = True
        try:
            yield
        finally:
            with self._lock:
                self._in_flight = False
                if self._closed:
                    SLOTS.release()

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            # A disconnected client cannot free a slot that the provider still uses.
            if self._deadline is not None and not self._in_flight:
                SLOTS.release()


def request_model(key: str, owner: int | ModelRun | None, endpoint: str, payload: dict, response_limit: int) -> dict:
    """Use an existing reservation, or reserve capacity for a single call."""
    if isinstance(owner, ModelRun):
        return send_to_provider(key, owner, endpoint, payload, response_limit)
    run = ModelRun()
    try:
        run.start(owner)
        return send_to_provider(key, run, endpoint, payload, response_limit)
    finally:
        run.close()


def send_to_provider(key: str, run: ModelRun, endpoint: str, payload: dict, response_limit: int) -> dict:
    with run.transport():
        connection = HTTPSConnection("dashscope.aliyuncs.com", timeout=min(6, run.remaining()))
        try:
            body = json.dumps(payload, ensure_ascii=False).encode()
            connection.request("POST", f"/compatible-mode/v1/{endpoint}", body=body, headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {key}",
            })
            set_read_timeout(connection, run)
            response = connection.getresponse()
            if response.status != 200:
                return {}
            data = bytearray()
            while len(data) <= response_limit:
                set_read_timeout(connection, run)
                chunk = response.read1(min(16_384, response_limit + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
            run.remaining()
            result = json.loads(data) if len(data) <= response_limit else None
            return result if isinstance(result, dict) else {}
        except (OSError, TransportError, ValueError):
            run.remaining()
            return {}
        finally:
            connection.close()


def set_read_timeout(connection, run):
    timeout = min(6, run.remaining())
    sock = getattr(connection, "sock", None)
    if sock is not None:
        sock.settimeout(timeout)


def structured_chat(key: str, owner: int | ModelRun, prompt: str, context: dict, max_tokens: int) -> dict:
    response = request_model(key, owner, "chat/completions", {
        "model": CHAT_MODEL,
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
