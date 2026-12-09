import secrets
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from .accounts import code_digest, identity
from .db import db_session, row
from .moderation_access import admin_identity, log_moderation
from .projects import Description, Form
from .recruitment import RecruitmentError
from .tasks import require_version
from .team_workspace import lock_resource, set_link_status

router = APIRouter()


class FeedbackInput(Form):
    target_type: Literal["project","article","resource"]
    target_id: int = Field(gt=0)
    category: Literal["outdated","incorrect","inappropriate","broken_link","other"]
    description: Description
    resource_version: int | None = Field(default=None, gt=0)


class ResolutionInput(Form):
    action: Literal["close","request_changes","hide"]
    resolution: Description


REPORT_SOURCES = {
    "project": """SELECT id FROM projects WHERE id=:id AND (owner_id=:u
                  OR (status<>'draft' AND hidden_at IS NULL))""",
    "article": """SELECT id FROM articles WHERE id=:id AND (author_id=:u
                  OR (published_version_id IS NOT NULL AND hidden_at IS NULL))""",
    "resource": """SELECT r.id FROM team_resources r JOIN memberships m ON m.project_id=r.project_id
                   WHERE r.id=:id AND m.user_id=:u AND m.left_at IS NULL""",
}


@router.post("/feedback", status_code=201)
def submit_feedback(data: FeedbackInput, user=Depends(identity), db: Session = Depends(db_session)):
    if not row(db,REPORT_SOURCES[data.target_type],id=data.target_id,u=user["id"]):
        raise RecruitmentError(404,"FEEDBACK_TARGET_NOT_FOUND","反馈对象不存在")
    if data.target_type == "resource" and data.category == "broken_link" and data.resource_version is not None:
        _, resource = lock_resource(db, data.target_id, user["id"])
        require_version(resource, data.resource_version)
        if resource.link_status not in {"reported", "broken"}:
            set_link_status(db, resource, "reported")
    target_ids = {f"{kind}_id": data.target_id if kind == data.target_type else None for kind in REPORT_SOURCES}
    report = row(db, """INSERT INTO feedback(author_id,project_id,article_id,resource_id,category,description)
        VALUES (:u,:project_id,:article_id,:resource_id,:category,:description) RETURNING *""",
        u=user["id"], category=data.category, description=data.description, **target_ids)
    db.commit()
    return dict(report)


@router.get("/me/feedback")
def my_feedback(page: int = Query(1,ge=1,le=100000), user=Depends(identity), db: Session = Depends(db_session)):
    reports = db.execute(text("""SELECT f.*,
        CASE WHEN p.hidden_at IS NULL AND p.status <> 'draft' THEN p.title END AS project_title,
        CASE WHEN a.hidden_at IS NULL THEN v.title END AS article_title,
        CASE WHEN reporter_membership.id IS NOT NULL THEN r.name END AS resource_name,
        CASE WHEN reporter_membership.id IS NOT NULL THEN r.project_id END AS resource_project_id
        FROM feedback f LEFT JOIN projects p ON p.id=f.project_id
        LEFT JOIN articles a ON a.id=f.article_id
        LEFT JOIN article_versions v ON v.id=a.published_version_id
        LEFT JOIN team_resources r ON r.id=f.resource_id
        LEFT JOIN memberships reporter_membership ON reporter_membership.project_id=r.project_id
            AND reporter_membership.user_id=:u AND reporter_membership.left_at IS NULL
        WHERE f.author_id=:u ORDER BY f.id DESC LIMIT 21 OFFSET :offset"""),
        {"u":user["id"],"offset":(page-1)*20}).mappings().all()
    return {"items":[dict(report) for report in reports[:20]],"has_more":len(reports)>20}


@router.get("/admin/feedback")
def feedback_queue(status: Literal["open","resolved"] = "open",
                   page: int = Query(1,ge=1,le=100000), user=Depends(admin_identity),
                   db: Session = Depends(db_session)):
    reports = db.execute(text("""SELECT f.*,p.title AS project_title,v.title AS article_title,
        r.name AS resource_name,rp.title AS resource_project_title,r.project_id AS resource_project_id,
        CASE WHEN p.id IS NOT NULL THEN p.status<>'draft' AND p.hidden_at IS NULL
             WHEN a.id IS NOT NULL THEN a.published_version_id IS NOT NULL AND a.hidden_at IS NULL
             ELSE false END AS public_target_available
        FROM feedback f LEFT JOIN projects p ON p.id=f.project_id
        LEFT JOIN articles a ON a.id=f.article_id
        LEFT JOIN article_versions v ON v.id=a.published_version_id
        LEFT JOIN team_resources r ON r.id=f.resource_id
        LEFT JOIN projects rp ON rp.id=r.project_id
        WHERE f.status=:s ORDER BY f.id DESC LIMIT 21 OFFSET :offset"""),
        {"s":status,"offset":(page-1)*20}).mappings().all()
    return {"items":[dict(report) for report in reports[:20]],"has_more":len(reports)>20}


def set_target_hidden(db, kind, target, actor, *, hidden):
    if kind not in {"project","article"}:
        raise RecruitmentError(422,"INVALID_MODERATION_ACTION","资料链接由团队维护，可结案或要求修改")
    table = "projects" if kind == "project" else "articles"
    updated = row(db,f"""UPDATE {table} SET hidden_at=CASE WHEN :hidden THEN clock_timestamp() ELSE NULL END
        WHERE id=:id AND (hidden_at IS NOT NULL) <> :hidden RETURNING id""",id=target,hidden=hidden)
    if updated:
        log_moderation(db,actor,kind,target,"hidden" if hidden else "restored","hidden" if hidden else "restored")


@router.post("/admin/feedback/{feedback_id}/resolve")
def resolve(feedback_id: int, data: ResolutionInput, user=Depends(admin_identity),
            db: Session = Depends(db_session)):
    report = row(db,"SELECT * FROM feedback WHERE id=:id FOR UPDATE",id=feedback_id)
    if not report:
        raise RecruitmentError(404,"FEEDBACK_NOT_FOUND","反馈不存在")
    if report.status != "open":
        raise RecruitmentError(409,"FEEDBACK_RESOLVED","反馈已处理")
    if data.action == "hide":
        kind = next(kind for kind in REPORT_SOURCES if report[f"{kind}_id"] is not None)
        set_target_hidden(db,kind,report[f"{kind}_id"],user["id"],hidden=True)
    updated = row(db, """UPDATE feedback SET status='resolved',resolution_action=:action,
        resolution=:resolution,handled_by=:u,handled_at=clock_timestamp() WHERE id=:id RETURNING *""",
        id=feedback_id,u=user["id"],**data.model_dump())
    log_moderation(db,user["id"],"feedback",feedback_id,data.action,"resolved")
    db.commit()
    return dict(updated)


@router.post("/admin/projects/{target_id}/hide", status_code=204)
def hide_project(target_id: int, user=Depends(admin_identity), db: Session = Depends(db_session)):
    if not row(db,"SELECT id FROM projects WHERE id=:id",id=target_id):
        raise RecruitmentError(404,"PROJECT_NOT_FOUND","项目不存在")
    set_target_hidden(db,"project",target_id,user["id"],hidden=True)
    db.commit()


@router.post("/admin/articles/{target_id}/hide", status_code=204)
def hide_article(target_id: int, user=Depends(admin_identity), db: Session = Depends(db_session)):
    if not row(db,"SELECT id FROM articles WHERE id=:id",id=target_id):
        raise RecruitmentError(404,"ARTICLE_NOT_FOUND","文章不存在")
    set_target_hidden(db,"article",target_id,user["id"],hidden=True)
    db.commit()


@router.post("/admin/projects/{target_id}/restore", status_code=204)
def restore_project(target_id: int, user=Depends(admin_identity), db: Session = Depends(db_session)):
    if not row(db,"SELECT id FROM projects WHERE id=:id",id=target_id):
        raise RecruitmentError(404,"PROJECT_NOT_FOUND","项目不存在")
    set_target_hidden(db,"project",target_id,user["id"],hidden=False)
    db.commit()


@router.post("/admin/articles/{target_id}/restore", status_code=204)
def restore_article(target_id: int, user=Depends(admin_identity), db: Session = Depends(db_session)):
    if not row(db,"SELECT id FROM articles WHERE id=:id",id=target_id):
        raise RecruitmentError(404,"ARTICLE_NOT_FOUND","文章不存在")
    set_target_hidden(db,"article",target_id,user["id"],hidden=False)
    db.commit()


@router.get("/me/moderation-notices")
def moderation_notices(user=Depends(identity), db: Session = Depends(db_session)):
    reports = db.execute(text("""SELECT f.id,f.project_id,f.article_id,f.resource_id,f.resolution_action,
        f.resolution,f.handled_at,p.title AS project_title,v.title AS article_title,
        r.name AS resource_name,r.project_id AS resource_project_id
        FROM feedback f LEFT JOIN projects p ON p.id=f.project_id
        LEFT JOIN articles a ON a.id=f.article_id
        LEFT JOIN article_versions v ON v.id=a.published_version_id
        LEFT JOIN team_resources r ON r.id=f.resource_id
        LEFT JOIN projects rp ON rp.id=r.project_id
        WHERE f.resolution_action IN ('request_changes','hide')
        AND (p.owner_id=:u OR a.author_id=:u OR rp.owner_id=:u OR (r.author_id=:u AND EXISTS (
            SELECT 1 FROM memberships m WHERE m.project_id=r.project_id AND m.user_id=:u AND m.left_at IS NULL)))
        ORDER BY f.handled_at DESC,f.id DESC LIMIT 100"""), {"u":user["id"]}).mappings()
    return {"items":[dict(report) for report in reports]}


@router.get("/admin/audit")
def audit(page: int = Query(1,ge=1,le=100000), user=Depends(admin_identity), db: Session = Depends(db_session)):
    entries = db.execute(text("""SELECT * FROM (
        SELECT 'moderation' AS stream,id,actor_id,object_type,object_id,action,result,created_at
        FROM moderation_events
        UNION ALL
        SELECT 'recruitment',id,actor_id,CASE WHEN application_id IS NULL THEN 'project' ELSE 'application' END,
            coalesce(application_id,project_id),action,'recorded',created_at FROM recruitment_events
        UNION ALL
        SELECT 'task',id,actor_id,'task',task_id,action,after_state->>'status',created_at FROM task_history
        WHERE action IN ('approved','returned','reassigned','assignee_departed')
        ) AS events ORDER BY created_at DESC,stream,id DESC LIMIT 21 OFFSET :offset"""),
        {"offset":(page-1)*20}).mappings().all()
    return {"items":[dict(entry) for entry in entries[:20]],"has_more":len(entries)>20}


@router.post("/admin/signup-codes", status_code=201)
def create_signup_code(user=Depends(admin_identity), db: Session = Depends(db_session)):
    code = secrets.token_urlsafe(20)
    db.execute(text("INSERT INTO signup_codes(digest) VALUES (:d)"),{"d":code_digest(code)})
    log_moderation(db,user["id"],"user",user["id"],"signup_code_issued","unused")
    db.commit()
    return {"invite_code":code}
