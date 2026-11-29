import json

from fastapi import APIRouter, Depends, Query
from pydantic import AnyHttpUrl, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from .accounts import identity
from .db import db_session, row
from .moderation_access import admin_identity, log_moderation
from .projects import Description, Form, Short
from .recruitment import RecruitmentError

router = APIRouter()


class Activity(Form):
    name: Short
    link: AnyHttpUrl = Field(max_length=2048)
    description: str = Field(default="", max_length=400)


class ClubInput(Form):
    name: str = Field(min_length=2, max_length=50)
    description: Description
    direction: Short
    activities: list[Activity] = Field(default_factory=list, max_length=30)


class ClubStatus(Form):
    active: bool


class ManagerInput(Form):
    username: str = Field(min_length=6, max_length=24)


def club_fields(data):
    return dict(name=data.name, description=data.description, direction=data.direction,
                activities=json.dumps([item.model_dump(mode="json") for item in data.activities]))


@router.get("/clubs")
def club_directory(direction: str = "", page: int = Query(1,ge=1,le=100000),
                   q: str = Query("", max_length=100),
                   db: Session = Depends(db_session)):
    results = db.execute(text("""SELECT id,name,description,direction,activities,updated_by,updated_at
        FROM clubs WHERE active AND (:d='' OR direction=:d)
        AND (:q='' OR position(lower(:q) in lower(name))>0 OR position(lower(:q) in lower(description))>0)
        ORDER BY id DESC LIMIT 21 OFFSET :offset"""),
        dict(d=direction, q=q.strip(), offset=(page-1)*20)).mappings().all()
    return {"items":[dict(club) for club in results[:20]],"has_more":len(results)>20}


@router.get("/clubs/{club_id}")
def club_details(club_id: int, db: Session = Depends(db_session)):
    club = row(db, "SELECT * FROM clubs WHERE id=:id AND active FOR SHARE", id=club_id)
    if not club:
        raise RecruitmentError(404, "CLUB_NOT_FOUND", "社团不存在")
    projects = db.execute(text("""SELECT id,title,direction,status,deadline FROM projects
        WHERE club_id=:id AND status<>'draft' AND hidden_at IS NULL ORDER BY id DESC LIMIT 20"""),
        {"id":club_id}).mappings()
    return dict(club, projects=[dict(project) for project in projects])


@router.get("/me/clubs")
def managed_clubs(user=Depends(identity), db: Session = Depends(db_session)):
    clubs = db.execute(text("""SELECT c.* FROM clubs c JOIN club_managers m ON m.club_id=c.id
        WHERE m.user_id=:u ORDER BY c.id"""), {"u": user["id"]}).mappings()
    return {"items":[dict(club) for club in clubs]}


@router.get("/admin/clubs")
def admin_clubs(user=Depends(admin_identity), db: Session = Depends(db_session)):
    clubs = db.execute(text("""SELECT c.*, ARRAY(SELECT u.username FROM club_managers m
        JOIN users u ON u.id=m.user_id WHERE m.club_id=c.id ORDER BY u.username) AS managers
        FROM clubs c ORDER BY c.id""")).mappings()
    return {"items":[dict(club) for club in clubs]}


@router.post("/admin/clubs", status_code=201)
def create_club(data: ClubInput, user=Depends(admin_identity), db: Session = Depends(db_session)):
    club = row(db, """INSERT INTO clubs(name,description,direction,activities,updated_by)
        VALUES (:name,:description,:direction,CAST(:activities AS jsonb),:u) RETURNING *""",
        u=user["id"], **club_fields(data))
    log_moderation(db,user["id"],"club",club.id,"created","active")
    db.commit()
    return dict(club)


def lock_club(db, club_id):
    club = row(db, "SELECT * FROM clubs WHERE id=:id FOR UPDATE", id=club_id)
    if not club:
        raise RecruitmentError(404, "CLUB_NOT_FOUND", "社团不存在")
    return club


@router.put("/clubs/{club_id}")
def update_club(club_id: int, data: ClubInput, user=Depends(identity), db: Session = Depends(db_session)):
    club = lock_club(db,club_id)
    if not row(db, "SELECT club_id FROM club_managers WHERE club_id=:c AND user_id=:u",
               c=club_id, u=user["id"]):
        raise RecruitmentError(403,"CLUB_MANAGER_REQUIRED","仅本社团管理员可维护")
    if not club.active:
        raise RecruitmentError(409,"CLUB_INACTIVE","社团已停用")
    saved = row(db, """UPDATE clubs SET name=:name,description=:description,direction=:direction,
        activities=CAST(:activities AS jsonb),updated_by=:u,updated_at=clock_timestamp()
        WHERE id=:id RETURNING *""", id=club_id,u=user["id"],**club_fields(data))
    db.commit()
    return dict(saved)


@router.put("/admin/clubs/{club_id}/status")
def set_club_status(club_id: int, data: ClubStatus, user=Depends(admin_identity), db: Session = Depends(db_session)):
    club = lock_club(db,club_id)
    if club.active != data.active:
        db.execute(text("UPDATE clubs SET active=:a,updated_by=:u,updated_at=clock_timestamp() WHERE id=:c"),
                   dict(a=data.active,u=user["id"],c=club_id))
        log_moderation(db,user["id"],"club",club_id,"status_changed","active" if data.active else "inactive")
    db.commit()
    return {"id":club_id,"active":data.active}


@router.put("/admin/clubs/{club_id}/managers", status_code=204)
def add_manager(club_id: int, data: ManagerInput, user=Depends(admin_identity),
                db: Session = Depends(db_session)):
    lock_club(db,club_id)
    target = row(db,"SELECT id FROM users WHERE username=:n",n=data.username.lower())
    if not target:
        raise RecruitmentError(404,"USER_NOT_FOUND","账号不存在")
    if row(db, """INSERT INTO club_managers(club_id,user_id) VALUES (:c,:u)
        ON CONFLICT DO NOTHING RETURNING user_id""", c=club_id,u=target.id):
        log_moderation(db,user["id"],"club",club_id,"manager_granted",str(target.id))
    db.commit()


@router.delete("/admin/clubs/{club_id}/managers/{username}", status_code=204)
def remove_manager(club_id: int, username: str, user=Depends(admin_identity),
                   db: Session = Depends(db_session)):
    lock_club(db,club_id)
    target = row(db, """DELETE FROM club_managers m USING users u
        WHERE m.club_id=:c AND m.user_id=u.id AND u.username=:n RETURNING m.user_id""",
        c=club_id,n=username.lower())
    if target:
        log_moderation(db,user["id"],"club",club_id,"manager_revoked",str(target.user_id))
    db.commit()
