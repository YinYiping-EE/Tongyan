from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from .accounts import identity
from .db import db_session, row
from .projects import Form, Short
from .recruitment import RecruitmentError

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


@router.put("/profile")
def save_profile(data: Profile, user=Depends(identity), db: Session = Depends(db_session)):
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
        RETURNING *""", u=user["id"], contact_supplied="contact" in data.model_fields_set, **fields)
    db.commit()
    return dict(profile)


@router.get("/favorites")
def favorites(user=Depends(identity), db: Session = Depends(db_session)):
    entries = db.execute(text("""SELECT f.project_id, f.created_at,
        CASE WHEN p.hidden_at IS NULL AND p.status <> 'draft' THEN p.title END AS title,
        CASE
            WHEN p.hidden_at IS NOT NULL OR p.status='draft' THEN 'unavailable'
            WHEN p.status='published' AND p.deadline<=clock_timestamp() THEN 'closed'
            WHEN p.status='published' AND NOT EXISTS (
                SELECT 1 FROM recruitment_roles r WHERE r.project_id=p.id AND r.is_open
                AND r.capacity > (SELECT count(*) FROM memberships m WHERE m.role_id=r.id AND m.left_at IS NULL)
            ) THEN 'full'
            ELSE p.status
        END AS status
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
