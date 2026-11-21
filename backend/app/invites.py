"""Run from backend: python -m app.invites"""
import hashlib
import secrets
from sqlalchemy import text
from .db import engine

if __name__ == "__main__":
    code = secrets.token_urlsafe(20)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO signup_codes(digest) VALUES (:d)"),
                     {"d":hashlib.sha256(code.encode()).hexdigest()})
    print(code)
