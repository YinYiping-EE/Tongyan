"""Guest preview and knowledge search share a 30-minute sliding window."""
from datetime import timedelta
import hashlib
import hmac
from ipaddress import ip_address, ip_network
import math
import secrets

from fastapi import HTTPException, Request, Response
from sqlalchemy import text

from .accounts import KEY, ORIGIN, PREFIX, identity
from .recruitment import RecruitmentError

COOKIE = "tongyan_guest"
LIMIT = 10
WINDOW = 1800


def digest(value):
    return hmac.digest(KEY.encode(), ("guest-search:" + value).encode(), hashlib.sha256)


def network_key(request):
    # Read the ASGI peer only. The trusted reverse proxy overwrites forwarded IPs.
    host = request.client.host if request.client else "unknown"
    try:
        ip = ip_address(host)
        host = str(ip_network((ip, 64), strict=False)) if ip.version == 6 else str(ip)
    except ValueError:
        pass
    return digest("network:" + host)


def charge_guest(request: Request, response: Response, db):
    if request.cookies.get("tongyan_session"):
        try:
            identity(request, db)
        except HTTPException as exc:
            if exc.status_code not in (401, 403):
                raise
        else:
            return

    token = request.cookies.get(COOKIE, "")
    nonce, _, signature = token.partition(".")
    issued = not (len(nonce) == 32 and token.isascii() and
                  hmac.compare_digest(signature, digest("cookie:" + nonce).hex()))
    if issued:
        nonce = secrets.token_hex(16)
    device, network = digest("device:" + nonce), network_key(request)
    # A missing or replaced cookie cannot start over after exhausting this browser's
    # allowance on the same network. Valid cookies still isolate shared-network users.
    hint = digest("hint:" + network.hex() + request.headers.get("user-agent", "")[:256])
    # Always take network then device locks. Distinct namespaces avoid lock inversion.
    for namespace, key in enumerate((network, device), 701):
        db.execute(text("SELECT pg_advisory_xact_lock(:ns, :key)"),
                   dict(ns=namespace, key=int.from_bytes(key[:4], "big", signed=True)))
    now = db.scalar(text("SELECT clock_timestamp()"))
    cutoff = now - timedelta(seconds=WINDOW)
    # Bound both device churn and aggregate traffic on a shared network.
    limits = [("network=:network", 60), ("device=:device", LIMIT)]
    if issued:
        limits.extend([("network=:network AND issued", LIMIT),
                       ("network=:network AND client_hint=:hint", LIMIT)])
    for condition, limit in limits:
        oldest = db.scalar(text(f"""SELECT searched_at FROM guest_search_events
            WHERE {condition} AND searched_at > :cutoff
            ORDER BY searched_at DESC OFFSET :skip LIMIT 1"""),
            dict(device=device, network=network, hint=hint, cutoff=cutoff, skip=limit - 1))
        if oldest:
            seconds = max(1, math.ceil((oldest - cutoff).total_seconds()))
            exc = RecruitmentError(429, "GUEST_SEARCH_LIMIT", "访客搜索已达上限，请登录或稍后再试。")
            exc.headers = {"Retry-After": str(seconds)}
            raise exc
    db.execute(text("""INSERT INTO guest_search_events(device,network,client_hint,issued,searched_at)
        VALUES (:device,:network,:hint,:issued,:now)"""), dict(device=device, network=network, hint=hint, issued=issued, now=now))
    db.execute(text("""DELETE FROM guest_search_events WHERE ctid IN
        (SELECT ctid FROM guest_search_events WHERE searched_at <= :cutoff LIMIT 100 FOR UPDATE SKIP LOCKED)"""),
        dict(cutoff=cutoff))
    db.commit()
    if issued:
        response.set_cookie(COOKIE, nonce + "." + digest("cookie:" + nonce).hex(),
                            path=PREFIX, max_age=86400, secure=ORIGIN.startswith("https://"),
                            httponly=True, samesite="strict")
