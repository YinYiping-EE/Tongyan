from fastapi import Depends
from sqlalchemy import text

from .accounts import identity
from .recruitment import RecruitmentError


def admin_identity(user=Depends(identity)):
    if not user["is_admin"]:
        raise RecruitmentError(403, "ADMIN_REQUIRED", "仅平台管理员可执行此操作")
    return user


def log_moderation(db, actor_id, object_type, object_id, action, result):
    db.execute(text("""INSERT INTO moderation_events(actor_id,object_type,object_id,action,result)
        VALUES (:actor,:kind,:item,:action,:result)"""),
        dict(actor=actor_id, kind=object_type, item=object_id, action=action, result=result))
