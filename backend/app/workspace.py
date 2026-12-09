from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from .accounts import identity
from .db import db_session, row
from .projects import Form, Short
from .recruitment import PUBLIC_RECRUITMENT_STATUS, RecruitmentError

router = APIRouter(prefix="/me")


class Profile(Form):
    display_name: str = Field(min_length=1, max_length=30)
    skills: list[Short] = Field(min_length=1, max_length=30)
    interest: Short
    weekly_hours: float = Field(ge=0.5, le=40)
    preferred_roles: list[Short] = Field(default_factory=list,max_length=12)
    experience: str = Field(default="", max_length=2000)
    contact: str | None = Field(default=None, max_length=200)
    share_contact: bool | None = None


@router.get("/profile")
def get_profile(user=Depends(identity), db: Session = Depends(db_session)):
    profile = row(db, "SELECT * FROM profiles WHERE user_id=:u", u=user["id"])
    return dict(profile) if profile else None


def write_profile(db, user_id, data):
    fields = data.model_dump()
    fields["contact"] = data.contact or None
    profile = row(db, """INSERT INTO profiles(user_id, display_name, skills, interest, weekly_hours, experience,
        preferred_roles, contact, share_contact)
        VALUES (:u, :display_name, :skills, :interest, :weekly_hours, :experience, :preferred_roles,
            :contact, coalesce(:share_contact,false) AND CAST(:contact AS text) IS NOT NULL)
        ON CONFLICT (user_id) DO UPDATE SET display_name=excluded.display_name, skills=excluded.skills,
            interest=excluded.interest, weekly_hours=excluded.weekly_hours, experience=excluded.experience,
            preferred_roles=excluded.preferred_roles,
            contact=CASE WHEN :contact_supplied THEN excluded.contact ELSE profiles.contact END,
            share_contact=coalesce(:share_contact,profiles.share_contact)
                AND (CASE WHEN :contact_supplied THEN excluded.contact ELSE profiles.contact END) IS NOT NULL,
            updated_at=clock_timestamp()
        RETURNING *""", u=user_id, contact_supplied="contact" in data.model_fields_set, **fields)
    return dict(profile)


@router.put("/profile")
def save_profile(data: Profile, user=Depends(identity), db: Session = Depends(db_session)):
    row(db, "SELECT id FROM users WHERE id=:id FOR NO KEY UPDATE", id=user["id"])
    profile = write_profile(db, user["id"], data)
    db.commit()
    return profile


@router.get("/action-items")
def action_items(user=Depends(identity), db: Session = Depends(db_session)):
    actor = {"user_id": user["id"]}
    invitations = db.execute(text("""SELECT i.id,p.title,r.name AS role_name,i.expires_at,
        LEAST(i.expires_at,p.deadline) AS confirmation_deadline
        FROM invitations i JOIN applications a ON a.id=i.application_id
        JOIN projects p ON p.id=a.project_id JOIN recruitment_roles r ON r.id=a.role_id
        WHERE a.applicant_id=:user_id AND a.status='awaiting_confirmation'
            AND i.expires_at>now() AND p.hidden_at IS NULL
        ORDER BY confirmation_deadline,i.id LIMIT 10"""), actor).mappings().all()
    reviews = db.execute(text("""SELECT p.id AS project_id,p.title,count(*) AS pending_count,
        min(a.id) AS first_application_id
        FROM applications a JOIN projects p ON p.id=a.project_id
        WHERE p.owner_id=:user_id AND p.hidden_at IS NULL AND a.status='pending_review'
        GROUP BY p.id ORDER BY min(a.created_at),p.id LIMIT 10"""), actor).mappings().all()
    tasks = db.execute(text("""SELECT t.id,t.project_id,t.title,t.deadline,
        CASE WHEN p.hidden_at IS NULL THEN p.title END AS project_title,
        CASE WHEN t.status='awaiting_review' THEN 'review'
             WHEN t.assignee_membership_id IS NULL THEN 'assign'
             ELSE 'work' END AS action
        FROM memberships m JOIN projects p ON p.id=m.project_id
        JOIN team_tasks t ON t.project_id=p.id
        WHERE m.user_id=:user_id AND m.left_at IS NULL AND (
            (t.assignee_membership_id=m.id AND t.status IN ('todo','in_progress'))
            OR (p.owner_id=m.user_id AND (t.status='awaiting_review'
                OR (t.assignee_membership_id IS NULL AND t.status='todo')))
        )
        ORDER BY t.deadline,t.id LIMIT 10"""), actor).mappings().all()
    return {"invitations": [dict(item) for item in invitations],
            "reviews": [dict(item) for item in reviews],
            "tasks": [dict(item) for item in tasks]}


@router.get("/favorites")
def favorites(user=Depends(identity), db: Session = Depends(db_session)):
    entries = db.execute(text(f"""SELECT f.project_id, f.created_at,
        CASE WHEN p.hidden_at IS NULL AND p.status <> 'draft' THEN p.title END AS title,
        CASE WHEN p.hidden_at IS NOT NULL OR p.status='draft' THEN 'unavailable'
            ELSE {PUBLIC_RECRUITMENT_STATUS} END AS status
        FROM favorites f JOIN projects p ON p.id=f.project_id
        WHERE f.user_id=:u ORDER BY f.created_at DESC, f.project_id DESC"""), {"u":user["id"]}).mappings()
    return {"items": [dict(entry) for entry in entries]}


@router.put("/favorites/{project_id}", status_code=204)
def add_favorite(project_id: int, user=Depends(identity), db: Session = Depends(db_session)):
    project = row(db, """SELECT id FROM projects WHERE id=:p AND status<>'draft' AND hidden_at IS NULL
                  FOR SHARE""", p=project_id)
    if not project:
        raise RecruitmentError(404, "PROJECT_NOT_FOUND", "项目不存在")
    db.execute(text("""INSERT INTO favorites(user_id, project_id) VALUES (:u, :p)
                    ON CONFLICT DO NOTHING"""), dict(u=user["id"], p=project_id))
    db.commit()


@router.delete("/favorites/{project_id}", status_code=204)
def remove_favorite(project_id: int, user=Depends(identity), db: Session = Depends(db_session)):
    db.execute(text("DELETE FROM favorites WHERE user_id=:u AND project_id=:p"),
               dict(u=user["id"], p=project_id))
    db.commit()
