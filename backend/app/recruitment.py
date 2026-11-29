from fastapi import HTTPException
from sqlalchemy import text

from .db import row


class RecruitmentError(HTTPException):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(status_code, message)
        self.code = code


# Shared by listing queries and write-time capacity checks.
ROLES_WITH_REMAINING = """(
    SELECT roles.*, roles.capacity - (
        SELECT count(*) FROM memberships
        WHERE role_id = roles.id AND left_at IS NULL
    ) AS remaining_capacity
    FROM recruitment_roles AS roles
)"""

# Public recruitment status uses the database clock and all roles of project p.
HAS_OPEN_ROLES = f"""EXISTS (SELECT 1 FROM {ROLES_WITH_REMAINING} available
    WHERE available.project_id=p.id AND available.is_open AND available.remaining_capacity>0)"""
PUBLIC_RECRUITMENT_STATUS = f"""CASE
    WHEN p.status<>'published' THEN p.status
    WHEN p.deadline<=now() THEN 'closed'
    WHEN NOT ({HAS_OPEN_ROLES}) THEN 'full'
    ELSE 'published'
END"""


def lock_project(db, project_id):
    """All recruitment writes take this lock before reading or changing members."""
    project = row(db, "SELECT * FROM projects WHERE id=:id FOR UPDATE", id=project_id)
    if not project:
        raise RecruitmentError(404, "PROJECT_NOT_FOUND", "项目不存在")
    return project


def require_open(project, now):
    if project.hidden_at or project.status != "published" or project.deadline <= now:
        raise RecruitmentError(409, "RECRUITMENT_CLOSED", "项目当前不接受申请或确认入队")


def require_capacity(db, project_id, role_id, hours=None):
    role = row(db, f"SELECT * FROM {ROLES_WITH_REMAINING} r WHERE id=:r AND project_id=:p",
               r=role_id, p=project_id)
    if not role:
        raise RecruitmentError(404, "ROLE_NOT_FOUND", "项目没有该岗位")
    if not role.is_open:
        raise RecruitmentError(409, "ROLE_CLOSED", "该岗位已停止招募")
    if role.remaining_capacity <= 0:
        raise RecruitmentError(409, "ROLE_FULL", "该岗位已满")
    if hours is not None and hours < role.min_hours:
        raise RecruitmentError(409, "HOURS_TOO_LOW", "每周投入时间低于岗位要求")
    return role


def record_event(db, project_id, user_id, action, application_id=None):
    db.execute(text("""INSERT INTO recruitment_events(project_id, actor_id, action, application_id, created_at)
                    VALUES (:p, :u, :action, :a, clock_timestamp())"""),
               dict(p=project_id, u=user_id, action=action, a=application_id))


def archive_recruitment(db, project_id, actor_id):
    db.execute(text("""INSERT INTO recruitment_versions(project_id,revision,actor_id,terms)
        SELECT p.id,p.recruitment_revision,:u,
            (to_jsonb(p) - ARRAY['hidden_at','status']) || jsonb_build_object(
              'roles',coalesce((SELECT jsonb_agg(to_jsonb(r) ORDER BY r.id)
                                FROM recruitment_roles r WHERE r.project_id=p.id),'[]'))
        FROM projects p WHERE p.id=:p
        ON CONFLICT (project_id,revision) DO NOTHING"""),dict(p=project_id,u=actor_id))
