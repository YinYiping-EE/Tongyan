from fastapi import APIRouter, Depends, Response
from pydantic import Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from .accounts import identity
from .db import db_session, row
from .projects import Form
from .recruitment import RecruitmentError, lock_project, record_event, require_capacity, require_open
from .team_access import team_access

router = APIRouter()


class ApplicationInput(Form):
    role_id: int = Field(gt=0)
    intent: str = Field(min_length=20, max_length=1000)
    weekly_hours: float = Field(ge=0.5, le=40)


class Decision(Form):
    reason: str = Field(min_length=1, max_length=500)


class AcceptInvitation(Form):
    recruitment_revision: int = Field(gt=0)


APPLICATION_VIEW = """
    SELECT a.*, CASE WHEN p.hidden_at IS NULL THEN p.title END AS project_title, r.name AS role_name,
           i.id AS invitation_id, i.expires_at AS invitation_expires_at,
           CASE WHEN i.id IS NOT NULL AND p.hidden_at IS NULL THEN LEAST(i.expires_at, p.deadline) END AS confirmation_deadline,
           i.recruitment_revision AS invitation_recruitment_revision,
           p.recruitment_revision AS current_recruitment_revision,
           (m.id IS NOT NULL AND m.left_at IS NULL) AS membership_active,
           a.status IN ('pending_review','awaiting_confirmation')
             AND coalesce(i.recruitment_revision,a.recruitment_revision) <> p.recruitment_revision AS recruitment_changed,
           CASE WHEN a.status='awaiting_confirmation' AND i.expires_at<=clock_timestamp()
                THEN 'expired' ELSE a.status END AS effective_status
    FROM applications a
    JOIN projects p ON p.id=a.project_id
    JOIN recruitment_roles r ON r.id=a.role_id
    LEFT JOIN invitations i ON i.application_id=a.id
    LEFT JOIN memberships m ON m.invitation_id=i.id
"""


def applications_view(db, where, value):
    result = db.execute(text(APPLICATION_VIEW + f" WHERE {where}=:key ORDER BY a.id DESC"),
                        {"key": value}).mappings()
    items = []
    for record in result:
        item = dict(record)
        item["status"] = item.pop("effective_status")
        items.append(item)
    return items


def current_time(db):
    return db.execute(text("SELECT clock_timestamp()")).scalar_one()


def update_status(db, app, user_id, status, reason=None, *, event_action=None):
    db.execute(text("""UPDATE applications SET status=:status, reason=:reason, updated_at=clock_timestamp()
                    WHERE id=:a"""), dict(status=status, reason=reason, a=app.id))
    record_event(db, app.project_id, user_id, event_action or status, app.id)


def locked_application(db, app_id, user_id, *, owner):
    scope = "p.owner_id" if owner else "a.applicant_id"
    target = row(db, f"""SELECT a.project_id FROM applications a JOIN projects p ON p.id=a.project_id
                     WHERE a.id=:a AND {scope}=:u""", a=app_id, u=user_id)
    if not target:
        raise RecruitmentError(404, "APPLICATION_NOT_FOUND", "申请不存在")
    project = lock_project(db, target.project_id)
    application = row(db, "SELECT * FROM applications WHERE id=:a", a=app_id)
    return project, application


@router.get("/me/applications")
def mine(user=Depends(identity), db: Session = Depends(db_session)):
    return {"items": applications_view(db, "a.applicant_id", user["id"])}


@router.get("/projects/{project_id}/applications")
def project_applications(project_id: int, user=Depends(identity), db: Session = Depends(db_session)):
    if not row(db, "SELECT id FROM projects WHERE id=:p AND owner_id=:u", p=project_id, u=user["id"]):
        raise RecruitmentError(404, "PROJECT_NOT_FOUND", "项目不存在")
    return {"items": applications_view(db, "a.project_id", project_id)}


@router.post("/projects/{project_id}/applications", status_code=201)
def apply(project_id: int, data: ApplicationInput, response: Response, user=Depends(identity),
          db: Session = Depends(db_session)):
    user_id = user["id"]
    project = lock_project(db, project_id)
    if project.hidden_at or project.status == "draft":
        raise RecruitmentError(404, "PROJECT_NOT_FOUND", "项目不存在")
    if project.owner_id == user_id or row(db, """SELECT id FROM memberships
        WHERE project_id=:p AND user_id=:u AND left_at IS NULL""", p=project_id, u=user_id):
        raise RecruitmentError(409, "ALREADY_MEMBER", "你已是团队成员")
    now = current_time(db)
    active = row(db, """SELECT a.*, i.expires_at FROM applications a
        LEFT JOIN invitations i ON i.application_id=a.id
        WHERE a.project_id=:p AND a.applicant_id=:u AND a.status IN ('pending_review','awaiting_confirmation')""",
        p=project_id, u=user_id)
    if active:
        if active.status == "awaiting_confirmation" and active.expires_at <= now:
            update_status(db, active, user_id, "expired")
        elif active.role_id == data.role_id and active.intent == data.intent and active.weekly_hours == data.weekly_hours:
            response.status_code = 200
            return applications_view(db, "a.id", active.id)[0]
        else:
            raise RecruitmentError(409, "APPLICATION_EXISTS", "你已有一条有效申请")
    require_open(project, now)
    require_capacity(db, project_id, data.role_id, data.weekly_hours)
    app = row(db, """INSERT INTO applications(applicant_id, project_id, role_id, intent, weekly_hours,
                  recruitment_revision, profile_snapshot)
        SELECT :u, :p, :r, :intent, :weekly_hours, :revision,
            jsonb_build_object('display_name',display_name,'skills',skills,'interest',interest,
                               'weekly_hours',weekly_hours,'experience',experience,'preferred_roles',preferred_roles)
        FROM profiles WHERE user_id=:u RETURNING id""",
        u=user_id, p=project_id, r=data.role_id, intent=data.intent, weekly_hours=data.weekly_hours,
        revision=project.recruitment_revision)
    if not app:
        raise RecruitmentError(409, "PROFILE_REQUIRED", "请先完善个人能力资料")
    record_event(db, project_id, user_id, "applied", app.id)
    result = applications_view(db, "a.id", app.id)[0]
    db.commit()
    return result


@router.post("/applications/{app_id}/withdraw")
def withdraw(app_id: int, user=Depends(identity), db: Session = Depends(db_session)):
    _, app = locked_application(db, app_id, user["id"], owner=False)
    if app.status == "awaiting_confirmation":
        invitation = row(db, "SELECT * FROM invitations WHERE application_id=:a", a=app.id)
        require_pending_invitation(db, app, invitation)
        mark_invitation_responded(db, invitation.id)
    elif app.status not in {"pending_review", "withdrawn"}:
        raise RecruitmentError(409, "APPLICATION_STATE", "当前申请状态不能撤回")
    if app.status != "withdrawn":
        update_status(db, app, user["id"], "withdrawn")
    db.commit()
    return {"id": app.id, "status": "withdrawn"}


@router.post("/applications/{app_id}/reject")
def reject(app_id: int, data: Decision, user=Depends(identity), db: Session = Depends(db_session)):
    _, app = locked_application(db, app_id, user["id"], owner=True)
    if app.status != "pending_review":
        raise RecruitmentError(409, "APPLICATION_STATE", "只能审核待审核的申请")
    update_status(db, app, user["id"], "rejected", data.reason)
    db.commit()
    return {"id": app.id, "status": "rejected"}


@router.post("/applications/{app_id}/invite")
def invite(app_id: int, user=Depends(identity), db: Session = Depends(db_session)):
    project, app = locked_application(db, app_id, user["id"], owner=True)
    now = current_time(db)
    if app.status == "awaiting_confirmation":
        existing = row(db, "SELECT * FROM invitations WHERE application_id=:a", a=app.id)
        if existing.expires_at > now:
            return dict(existing, status="awaiting_confirmation",
                        confirmation_deadline=min(existing.expires_at, project.deadline))
        raise RecruitmentError(409, "INVITATION_EXPIRED", "邀请已过期")
    if app.status != "pending_review":
        raise RecruitmentError(409, "APPLICATION_STATE", "当前申请不能发出邀请")
    require_open(project, now)
    require_capacity(db, project.id, app.role_id, app.weekly_hours)
    invitation = row(db, """INSERT INTO invitations(application_id, sender_id, expires_at, recruitment_revision)
                         VALUES (:a, :u, clock_timestamp() + interval '72 hours', :revision) RETURNING *""",
                     a=app.id, u=user["id"], revision=project.recruitment_revision)
    update_status(db, app, user["id"], "awaiting_confirmation")
    db.commit()
    return dict(invitation, status="awaiting_confirmation",
                confirmation_deadline=min(invitation.expires_at, project.deadline))


def locked_invitation(db, invitation_id, user_id):
    target = row(db, """SELECT a.id FROM invitations i JOIN applications a ON a.id=i.application_id
                     WHERE i.id=:i AND a.applicant_id=:u""", i=invitation_id, u=user_id)
    if not target:
        raise RecruitmentError(404, "INVITATION_NOT_FOUND", "邀请不存在")
    project, app = locked_application(db, target.id, user_id, owner=False)
    invitation = row(db, "SELECT * FROM invitations WHERE id=:i", i=invitation_id)
    return project, app, invitation


def require_pending_invitation(db, app, invitation):
    now = current_time(db)
    if invitation.expires_at <= now or app.status == "expired":
        raise RecruitmentError(409, "INVITATION_EXPIRED", "邀请已过期")
    if app.status != "awaiting_confirmation":
        raise RecruitmentError(409, "APPLICATION_STATE", "当前邀请已处理")
    return now


def mark_invitation_responded(db, invitation_id):
    db.execute(text("UPDATE invitations SET responded_at=clock_timestamp() WHERE id=:i"), {"i": invitation_id})


@router.post("/invitations/{invitation_id}/accept")
def accept(invitation_id: int, data: AcceptInvitation | None = None, user=Depends(identity),
           db: Session = Depends(db_session)):
    project, app, invitation = locked_invitation(db, invitation_id, user["id"])
    previous = row(db, "SELECT * FROM memberships WHERE invitation_id=:i", i=invitation.id)
    if previous:
        if previous.left_at:
            raise RecruitmentError(409, "MEMBERSHIP_ENDED", "该成员关系已结束")
        return {"status": "joined", "membership": dict(previous)}
    now = require_pending_invitation(db, app, invitation)
    require_open(project, now)
    require_capacity(db, project.id, app.role_id, app.weekly_hours)
    acknowledged = data.recruitment_revision if data else invitation.recruitment_revision
    if acknowledged != project.recruitment_revision:
        raise RecruitmentError(409,"RECRUITMENT_CHANGED","招募条件已经更新，请核对最新信息后确认")
    member = row(db, """INSERT INTO memberships(project_id,user_id,role_id,application_id,invitation_id,
                     accepted_recruitment_revision) VALUES (:p,:u,:r,:a,:i,:revision) RETURNING *""",
                 p=project.id,u=user["id"],r=app.role_id,a=app.id,i=invitation.id,
                 revision=project.recruitment_revision)
    mark_invitation_responded(db, invitation.id)
    update_status(db, app, user["id"], "joined")
    db.commit()
    return {"status": "joined", "membership": dict(member)}


@router.post("/invitations/{invitation_id}/decline")
def decline(invitation_id: int, data: Decision, user=Depends(identity), db: Session = Depends(db_session)):
    _, app, invitation = locked_invitation(db, invitation_id, user["id"])
    require_pending_invitation(db, app, invitation)
    mark_invitation_responded(db, invitation.id)
    update_status(db, app, user["id"], "rejected", data.reason, event_action="invitation_declined")
    db.commit()
    return {"id": app.id, "status": "rejected"}


@router.get("/me/teams")
def teams(user=Depends(identity), db: Session = Depends(db_session)):
    records = db.execute(text("""SELECT m.id AS membership_id, m.project_id, m.role_id, p.status,
        CASE WHEN p.hidden_at IS NULL THEN p.title END AS title, p.owner_id=m.user_id AS is_owner,
        r.name AS role_name
        FROM memberships m JOIN projects p ON p.id=m.project_id
        LEFT JOIN recruitment_roles r ON r.id=m.role_id AND r.project_id=m.project_id
        WHERE m.user_id=:u AND m.left_at IS NULL ORDER BY m.id DESC"""),
        {"u": user["id"]}).mappings()
    return {"items": [dict(team) for team in records]}


@router.get("/projects/{project_id}/team")
def team(project_id: int, user=Depends(identity), db: Session = Depends(db_session)):
    team_access(db, project_id, user["id"])
    members = db.execute(text("""SELECT m.id, m.role_id, m.joined_at, m.user_id,
        coalesce(profiles.display_name, users.username) AS display_name,
        CASE WHEN profiles.share_contact THEN profiles.contact END AS contact
        FROM memberships m JOIN users ON users.id=m.user_id
        LEFT JOIN profiles ON profiles.user_id=m.user_id
        WHERE m.project_id=:p AND m.left_at IS NULL ORDER BY m.id"""),
        {"p": project_id}).mappings()
    return {"project_id": project_id, "members": [dict(member) for member in members]}
