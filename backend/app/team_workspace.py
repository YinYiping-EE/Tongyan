from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import AnyHttpUrl, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from .accounts import identity
from .db import db_session, row
from .projects import Description, Form, Short
from .recruitment import RecruitmentError, record_event
from .tasks import Versioned, capture_task, record_task, require_version
from .team_access import team_access

router = APIRouter()


class ResourceInput(Form):
    name: Short
    url: AnyHttpUrl = Field(max_length=2048)
    description: Description


class ResourceEdit(ResourceInput, Versioned):
    pass


class ResourceReview(Versioned):
    status: Literal["working", "broken"]


def lock_resource(db, resource_id, user_id):
    entry = row(db, """SELECT r.project_id FROM team_resources r JOIN memberships m ON m.project_id=r.project_id
        WHERE r.id=:id AND m.user_id=:u AND m.left_at IS NULL""", id=resource_id, u=user_id)
    if not entry:
        raise RecruitmentError(404, "RESOURCE_NOT_FOUND", "资料不存在")
    project, _ = team_access(db, entry.project_id, user_id, write=True)
    return project, row(db, "SELECT * FROM team_resources WHERE id=:id", id=resource_id)


def editable_resource(db, resource_id, user_id, version):
    project, current = lock_resource(db, resource_id, user_id)
    if user_id not in {project.owner_id, current.author_id}:
        raise RecruitmentError(403, "RESOURCE_EDITOR_REQUIRED", "仅资料提交者或项目负责人可修改")
    require_version(current, version)
    return current


def set_link_status(db, current, status):
    if current.link_status == status:
        return current
    return row(db, """UPDATE team_resources SET link_status=:status,version=version+1,updated_at=clock_timestamp()
        WHERE id=:id RETURNING *""", id=current.id, status=status)


@router.get("/projects/{project_id}/resources")
def resources(project_id: int, user=Depends(identity), db: Session = Depends(db_session)):
    team_access(db, project_id, user["id"])
    entries = db.execute(text("SELECT * FROM team_resources WHERE project_id=:p ORDER BY id"),
                         {"p": project_id}).mappings()
    return {"items": [dict(entry) for entry in entries]}


@router.post("/projects/{project_id}/resources", status_code=201)
def create_resource(project_id: int, data: ResourceInput, user=Depends(identity),
                    db: Session = Depends(db_session)):
    team_access(db, project_id, user["id"], write=True)
    entry = row(db, """INSERT INTO team_resources(project_id,author_id,name,url,description)
        VALUES (:p,:u,:name,:url,:description) RETURNING *""",
        p=project_id, u=user["id"], **data.model_dump(mode="json"))
    db.commit()
    return dict(entry)


@router.put("/resources/{resource_id}")
def edit_resource(resource_id: int, data: ResourceEdit, user=Depends(identity),
                  db: Session = Depends(db_session)):
    editable_resource(db, resource_id, user["id"], data.version)
    revised = row(db, """UPDATE team_resources SET name=:name,url=:url,description=:description,
        link_status=CASE WHEN url=:url THEN link_status ELSE 'unchecked' END,
        version=version+1, updated_at=clock_timestamp() WHERE id=:id RETURNING *""",
        id=resource_id, **data.model_dump(mode="json", exclude={"version"}))
    db.commit()
    return dict(revised)


@router.put("/resources/{resource_id}/link-status")
def review_resource_link(resource_id: int, data: ResourceReview, user=Depends(identity),
                         db: Session = Depends(db_session)):
    current = editable_resource(db, resource_id, user["id"], data.version)
    updated = set_link_status(db, current, data.status)
    db.commit()
    return dict(updated)


def end_membership(db, member, actor_id, action):
    tasks = db.execute(text("""SELECT id FROM team_tasks
        WHERE assignee_membership_id=:m AND status<>'completed' ORDER BY id"""),
        {"m":member.id}).scalars().all()
    for task_id in tasks:
        before = capture_task(db, task_id)
        db.execute(text("""UPDATE team_tasks SET assignee_membership_id=NULL,status='todo',output_url=NULL,
            version=version+1,updated_at=clock_timestamp() WHERE id=:id"""), {"id":task_id})
        record_task(db, task_id, actor_id, "assignee_departed", before)
    db.execute(text("UPDATE memberships SET left_at=clock_timestamp() WHERE id=:m"), {"m":member.id})
    record_event(db, member.project_id, actor_id, action, member.application_id)
    db.commit()
    return {"membership_id": member.id, "status": "ended"}


@router.post("/projects/{project_id}/team/leave")
def leave(project_id: int, user=Depends(identity), db: Session = Depends(db_session)):
    project, member = team_access(db, project_id, user["id"], write=True)
    if project.owner_id == user["id"]:
        raise RecruitmentError(409, "OWNER_CANNOT_LEAVE", "负责人不能从自己的项目退出")
    return end_membership(db, member, user["id"], "member_left")


@router.post("/projects/{project_id}/team/members/{membership_id}/remove")
def remove_member(project_id: int, membership_id: int, user=Depends(identity),
                  db: Session = Depends(db_session)):
    project, _ = team_access(db, project_id, user["id"], owner=True, write=True)
    member = row(db, """SELECT * FROM memberships WHERE id=:id AND project_id=:p AND left_at IS NULL""",
                 id=membership_id, p=project_id)
    if not member:
        raise RecruitmentError(404, "MEMBER_NOT_FOUND", "成员不存在")
    if member.user_id == project.owner_id:
        raise RecruitmentError(409, "OWNER_CANNOT_LEAVE", "不能移除项目负责人")
    return end_membership(db, member, user["id"], "member_removed")
