"""Daily allowances for interactive AI requests."""
from datetime import datetime, time, timedelta
import os
from zoneinfo import ZoneInfo

from sqlalchemy import text

BEIJING = ZoneInfo("Asia/Shanghai")
DAILY_LIMIT = int(os.environ.get("TONGYAN_AI_DAILY_LIMIT", "30"))
if not 1 <= DAILY_LIMIT <= 10_000:
    raise RuntimeError("TONGYAN_AI_DAILY_LIMIT must be between 1 and 10000")


def usage_day():
    return datetime.now(BEIJING).date()


def account_usage(db, user_id):
    from .db import row

    today = usage_day()
    quota = row(db, """SELECT coalesce(d.used,0) AS used,coalesce(u.ai_daily_limit,:default) AS limit
        FROM users u LEFT JOIN ai_daily_usage d ON d.user_id=u.id AND d.usage_day=:day
        WHERE u.id=:id""", id=user_id, day=today, default=DAILY_LIMIT)
    reset = datetime.combine(today + timedelta(days=1), time.min, BEIJING)
    return dict(quota, remaining=max(0, quota.limit - quota.used), resets_at=reset)


def charge_request(user_id):
    from .db import engine, row
    from .recruitment import RecruitmentError

    with engine.begin() as connection:
        account = row(connection, """SELECT ai_daily_limit,suspended_at FROM users
            WHERE id=:id FOR NO KEY UPDATE""", id=user_id)
        if not account or account.suspended_at is not None:
            raise RecruitmentError(401, "ACCOUNT_UNAVAILABLE", "账号无法使用 AI 服务")
        limit = DAILY_LIMIT if account.ai_daily_limit is None else account.ai_daily_limit
        if limit == 0:
            raise RecruitmentError(429, "AI_DAILY_LIMIT", "此账号当前没有 AI 额度")
        used = connection.execute(text("""INSERT INTO ai_daily_usage(user_id,usage_day,used)
            VALUES (:id,:day,1)
            ON CONFLICT (user_id) DO UPDATE SET usage_day=excluded.usage_day,
                used=CASE WHEN ai_daily_usage.usage_day=excluded.usage_day THEN ai_daily_usage.used+1 ELSE 1 END
            WHERE ai_daily_usage.usage_day<excluded.usage_day
               OR (ai_daily_usage.usage_day=excluded.usage_day AND ai_daily_usage.used<:limit)
            RETURNING used"""), {"id": user_id, "day": usage_day(), "limit": limit}).scalar_one_or_none()
    if used is None:
        raise RecruitmentError(429, "AI_DAILY_LIMIT", "今日 AI 额度已用完，北京时间零点重置")
