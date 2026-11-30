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
    today = usage_day()
    used = db.execute(text("""SELECT used FROM ai_daily_usage
        WHERE user_id=:id AND usage_day=:day"""), {"id": user_id, "day": today}).scalar_one_or_none() or 0
    reset = datetime.combine(today + timedelta(days=1), time.min, BEIJING)
    return {"used": used, "limit": DAILY_LIMIT, "remaining": max(0, DAILY_LIMIT - used), "resets_at": reset}


def charge_request(user_id):
    from .db import engine
    from .recruitment import RecruitmentError

    with engine.begin() as connection:
        used = connection.execute(text("""INSERT INTO ai_daily_usage(user_id,usage_day,used)
            VALUES (:id,:day,1)
            ON CONFLICT (user_id) DO UPDATE SET usage_day=excluded.usage_day,
                used=CASE WHEN ai_daily_usage.usage_day=excluded.usage_day THEN ai_daily_usage.used+1 ELSE 1 END
            WHERE ai_daily_usage.usage_day<excluded.usage_day
               OR (ai_daily_usage.usage_day=excluded.usage_day AND ai_daily_usage.used<:limit)
            RETURNING used"""), {"id": user_id, "day": usage_day(), "limit": DAILY_LIMIT}).scalar_one_or_none()
    if used is None:
        raise RecruitmentError(429, "AI_DAILY_LIMIT", "今日 AI 额度已用完，北京时间零点重置")
