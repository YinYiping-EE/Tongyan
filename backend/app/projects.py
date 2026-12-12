from datetime import datetime, timezone
from hashlib import sha256
import json
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, AwareDatetime, ConfigDict, Field, StringConstraints, ValidationError, model_validator
from sqlalchemy import text
from sqlalchemy.orm import Session
from .accounts import identity
from .db import db_session, row
from .recruitment import (HAS_OPEN_ROLES, PUBLIC_RECRUITMENT_STATUS, ROLES_WITH_REMAINING,
                          RecruitmentError, archive_recruitment, record_event)

router = APIRouter(prefix="/projects")
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
PUBLIC_PROJECT = "p.status<>'draft' AND p.hidden_at IS NULL"

class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

class Role(Form):
    name: str = Field(min_length=2, max_length=30)
    capacity: int = Field(ge=1, le=20)
    min_hours: float = Field(ge=0.5, le=40)
    accepts_beginners: bool
    prerequisites: Description
    responsibilities: Description
    required_skills: list[Short] = Field(default_factory=list, max_length=30)

class ProjectFields(Form):
    title: str = Field(min_length=5, max_length=60)
    category: Short
    direction: Short
    summary: str | None = Field(default=None, max_length=2000)
    goal: Description
    expected_output: Description
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    deadline: AwareDatetime
    club_id: int | None = Field(default=None,gt=0)

    @model_validator(mode="after")
    def validate_dates(self):
        if self.starts_at >= self.ends_at or self.deadline > self.ends_at:
            raise ValueError("结束时间必须晚于开始时间，招募截止不能晚于结束时间")
        return self


class Project(ProjectFields):
    roles: list[Role] = Field(min_length=1, max_length=50)


DraftToken = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class DraftUpdate(Project):
    draft_token: DraftToken | None = None


class DraftPublication(Form):
    draft_token: DraftToken


class ManagedRole(Role):
    id: int | None = Field(default=None, gt=0)
    is_open: bool


class ProjectRevision(ProjectFields):
    revision: int = Field(gt=0)
    roles: list[ManagedRole] = Field(min_length=1, max_length=50)


class CopyProject(Form):
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    deadline: AwareDatetime
    club_id: int | None = Field(default=None, gt=0)


class RecruitmentStatus(Form):
    status: Literal["paused", "published", "ended"]


def require_club_permission(db, club_id, user_id):
    if club_id is None:
        return
    club = row(db, "SELECT active FROM clubs WHERE id=:c FOR SHARE", c=club_id)
    if not club or not row(db, "SELECT user_id FROM club_managers WHERE club_id=:c AND user_id=:u",
                           c=club_id,u=user_id):
        raise RecruitmentError(403,"CLUB_MANAGER_REQUIRED","当前账号无权使用此社团归属")
    if not club.active:
        raise RecruitmentError(409,"CLUB_INACTIVE","社团已停用")

def attach_roles(db, projects, predicates="TRUE", params=None):
    by_id = {p.id: dict(p, roles=[]) for p in projects}
    if by_id:
        roles = db.execute(text(f"""SELECT * FROM {ROLES_WITH_REMAINING} r
            WHERE project_id=ANY(:ids) AND ({predicates}) ORDER BY id"""),
            dict(params or {}, ids=list(by_id))).mappings()
        for role in roles:
            by_id[role.project_id]["roles"].append(dict(role))
    return list(by_id.values())


def draft_token(project):
    fields = {name: project[name] for name in ProjectFields.model_fields}
    roles = [{name: role[name] for name in ManagedRole.model_fields} for role in project["roles"]]
    encoded = jsonable_encoder({"id": project["id"], "fields": fields, "roles": roles})
    return sha256(json.dumps(encoded, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def owner_project(project):
    if project["status"] == "draft":
        project["draft_token"] = draft_token(project)
    return project


def require_current_draft(db, locked_project, expected):
    if expected is not None and expected != draft_token(attach_roles(db, [locked_project])[0]):
        raise RecruitmentError(409, "DRAFT_CHANGED", "草稿已更新，请核对最新内容后再操作")

def insert_roles(db, pid, roles):
    if roles:
        db.execute(text("""INSERT INTO recruitment_roles(project_id,name,capacity,min_hours,accepts_beginners,
            prerequisites,responsibilities,required_skills,is_open) VALUES(:pid,:name,:capacity,:min_hours,
            :accepts_beginners,:prerequisites,:responsibilities,:required_skills,:is_open)"""),
            [dict(is_open=True,pid=pid) | r.model_dump(exclude={"id"}) for r in roles])


def create_draft(db, data, owner):
    require_club_permission(db,data.club_id,owner)
    p = row(db, """INSERT INTO projects(owner_id,title,category,direction,summary,goal,expected_output,
        starts_at,ends_at,deadline,club_id)
        VALUES(:owner,:title,:category,:direction,:summary,:goal,:expected_output,:starts_at,:ends_at,:deadline,:club_id)
        RETURNING *""",
        owner=owner, **data.model_dump(exclude={"roles"}))
    insert_roles(db, p.id, data.roles)
    result = attach_roles(db,[p])[0]
    db.commit()
    return owner_project(result)


@router.post("", status_code=201)
def save(data: Project, user=Depends(identity), db: Session=Depends(db_session)):
    return create_draft(db,data,user["id"])


@router.put("/{project_id}")
def edit_draft(project_id:int, data:DraftUpdate, user=Depends(identity), db:Session=Depends(db_session)):
    p = row(db,"SELECT * FROM projects WHERE id=:p AND owner_id=:u FOR UPDATE",p=project_id,u=user["id"])
    if not p:
        raise HTTPException(404,"项目不存在")
    if p.hidden_at:
        raise HTTPException(409,"仅草稿可以修改")
    require_current_draft(db, p, data.draft_token)
    if p.status != "draft":
        raise HTTPException(409,"仅草稿可以修改")
    require_club_permission(db,data.club_id,user["id"])
    saved = row(db,"""UPDATE projects SET title=:title,category=:category,direction=:direction,club_id=:club_id,
        summary=coalesce(:summary,summary),goal=:goal,expected_output=:expected_output,
        starts_at=:starts_at,ends_at=:ends_at,deadline=:deadline
        WHERE id=:p RETURNING *""",p=project_id,**data.model_dump(exclude={"roles", "draft_token"}))
    db.execute(text("DELETE FROM recruitment_roles WHERE project_id=:p"),{"p":project_id})
    insert_roles(db, project_id, data.roles)
    result = attach_roles(db,[saved])[0]
    db.commit()
    return owner_project(result)

@router.get("/mine")
def mine(user=Depends(identity), db: Session=Depends(db_session)):
    records = db.execute(text("SELECT * FROM projects WHERE owner_id=:u ORDER BY id DESC"), {"u":user["id"]}).mappings()
    return [owner_project(project) for project in attach_roles(db, records)]

@router.post("/{project_id}/publish")
def publish(project_id:int, data: DraftPublication | None = None, user=Depends(identity),
            db:Session=Depends(db_session)):
    p = row(db, "SELECT * FROM projects WHERE id=:p AND owner_id=:u FOR UPDATE",p=project_id,u=user["id"])
    if not p:
        raise HTTPException(404, "项目不存在")
    if p.hidden_at or p.status not in {"draft", "published"}:
        raise RecruitmentError(409, "PROJECT_STATE", "项目当前不能发布")
    require_current_draft(db, p, data.draft_token if data else None)
    if p.deadline <= datetime.now(timezone.utc):
        raise HTTPException(409, "招募已截止")
    if p.status == "draft":
        require_club_permission(db,p.club_id,user["id"])
        db.execute(text("UPDATE projects SET status='published' WHERE id=:p"), {"p":p.id})
        db.execute(text("INSERT INTO memberships(project_id,user_id) VALUES (:p,:u)"),
                   {"p":p.id, "u":user["id"]})
        archive_recruitment(db,p.id,user["id"])
        record_event(db, p.id, user["id"], "published")
    db.commit()
    return {"id":p.id,"status":"published"}


@router.put("/{project_id}/recruitment")
def revise_recruitment(project_id: int, data: ProjectRevision, user=Depends(identity),
                       db: Session = Depends(db_session)):
    project = row(db, """SELECT * FROM projects WHERE id=:p AND owner_id=:u FOR UPDATE""",
                  p=project_id,u=user["id"])
    if not project:
        raise RecruitmentError(404,"PROJECT_NOT_FOUND","项目不存在")
    if project.hidden_at or project.status not in {"published","paused"}:
        raise RecruitmentError(409,"PROJECT_STATE","当前项目不能修改招募条件")
    if data.revision != project.recruitment_revision:
        raise RecruitmentError(409,"RECRUITMENT_REVISION_CONFLICT","招募条件已有更新，请刷新后重试")
    if data.club_id != project.club_id:
        require_club_permission(db,data.club_id,user["id"])
    result = write_project_revision(db, project, data, user["id"])
    db.commit()
    return result


def write_project_revision(db, project, data, actor_id, *, clear_summary=False):
    project_id = project.id
    if data.ends_at < project.ends_at and row(db, """SELECT id FROM team_tasks
        WHERE project_id=:p AND deadline>:end AND status<>'completed' LIMIT 1""", p=project_id,end=data.ends_at):
        raise RecruitmentError(409,"PROJECT_END_CONFLICT","项目结束时间不能早于未完成任务的截止时间")
    roles = db.execute(text(f"""SELECT id,capacity,remaining_capacity FROM {ROLES_WITH_REMAINING} r
        WHERE project_id=:p"""),{"p":project_id}).mappings()
    occupied = {role.id:role.capacity-role.remaining_capacity for role in roles}
    submitted = [role.id for role in data.roles if role.id is not None]
    if len(submitted) != len(set(submitted)) or set(submitted) != set(occupied):
        raise RecruitmentError(422,"RECRUITMENT_ROLE_IDS","所有已有岗位须按原编号提交，停招请关闭岗位")
    for role in data.roles:
        if role.id is not None and role.capacity < occupied[role.id]:
            raise RecruitmentError(409,"CAPACITY_BELOW_MEMBERS","岗位名额不能小于已确认成员数")

    revision_bump = int(project.status != "draft")
    saved = row(db, """UPDATE projects SET title=:title,category=:category,direction=:direction,
        club_id=:club_id,summary=CASE WHEN :clear_summary THEN :summary ELSE coalesce(:summary,summary) END,
        goal=:goal,expected_output=:expected_output,
        starts_at=:starts_at,ends_at=:ends_at,
        deadline=:deadline,recruitment_revision=recruitment_revision+:bump WHERE id=:p RETURNING *""",
        p=project_id,bump=revision_bump,clear_summary=clear_summary,
        **data.model_dump(include=set(ProjectFields.model_fields)))
    updates = [role.model_dump() for role in data.roles if role.id is not None]
    if updates:
        db.execute(text("""UPDATE recruitment_roles SET name=:name,capacity=:capacity,min_hours=:min_hours,
            accepts_beginners=:accepts_beginners,prerequisites=:prerequisites,responsibilities=:responsibilities,
            required_skills=:required_skills,is_open=:is_open WHERE id=:id"""),updates)
    insert_roles(db,project_id,[role for role in data.roles if role.id is None])
    if revision_bump:
        archive_recruitment(db,project_id,actor_id)
        record_event(db,project_id,actor_id,"recruitment_revised")
    return attach_roles(db,[saved])[0]


@router.get("/{project_id}/recruitment/history")
def recruitment_history(project_id: int, page: int = Query(1,ge=1,le=100000),
                        user=Depends(identity), db: Session = Depends(db_session)):
    if not row(db,"SELECT id FROM projects WHERE id=:p AND owner_id=:u",p=project_id,u=user["id"]):
        raise RecruitmentError(404,"PROJECT_NOT_FOUND","项目不存在")
    revisions = db.execute(text("""SELECT * FROM recruitment_versions
        WHERE project_id=:p ORDER BY revision DESC LIMIT 21 OFFSET :offset"""),
        dict(p=project_id,offset=(page-1)*20)).mappings().all()
    return {"items":[dict(version) for version in revisions[:20]],"has_more":len(revisions)>20}


@router.get("/{project_id}/recruitment/events")
def recruitment_events(project_id: int, before: int | None = Query(None, ge=1, le=9223372036854775807),
                       user=Depends(identity), db: Session = Depends(db_session)):
    if not row(db, "SELECT id FROM projects WHERE id=:p AND owner_id=:u", p=project_id, u=user["id"]):
        raise RecruitmentError(404, "PROJECT_NOT_FOUND", "项目不存在")
    query = """SELECT id, actor_id, application_id, action, created_at
        FROM recruitment_events WHERE project_id=:p"""
    params = {"p": project_id}
    if before is not None:
        query += " AND id<:before"
        params["before"] = before
    records = db.execute(text(query + " ORDER BY id DESC LIMIT 21"), params).mappings().all()
    page = records[:20]
    return {"items": [dict(event) for event in page], "next_before": page[-1].id if len(records) > 20 else None}


@router.post("/{project_id}/copy", status_code=201)
def copy_project(project_id: int, dates: CopyProject, user=Depends(identity), db: Session = Depends(db_session)):
    source = row(db, """SELECT * FROM projects WHERE id=:p AND owner_id=:u AND hidden_at IS NULL FOR SHARE""",
                 p=project_id,u=user["id"])
    if not source:
        raise RecruitmentError(404,"PROJECT_NOT_FOUND","项目不存在")
    source_roles = db.execute(text("SELECT * FROM recruitment_roles WHERE project_id=:p ORDER BY id"),
                              {"p":project_id}).mappings().all()
    selected = [role for role in source_roles if role.is_open] or source_roles
    roles = [Role.model_validate({key:role[key] for key in Role.model_fields}) for role in selected]
    fields = {key:source[key] for key in ProjectFields.model_fields if key not in CopyProject.model_fields}
    try:
        copy = Project(**fields,**dates.model_dump(),roles=roles)
    except ValidationError as exc:
        raise RecruitmentError(422,"INVALID_COPY_FIELDS","复制项目的字段或日期不符合发布规则") from exc
    if copy.deadline <= datetime.now(timezone.utc):
        raise RecruitmentError(422,"INVALID_COPY_FIELDS","新项目的招募截止时间须晚于当前时间")
    return create_draft(db,copy,user["id"])


@router.post("/{project_id}/recruitment-status")
def set_recruitment_status(project_id: int, data: RecruitmentStatus, user=Depends(identity),
                           db: Session = Depends(db_session)):
    project = row(db, "SELECT * FROM projects WHERE id=:p AND owner_id=:u FOR UPDATE",
                  p=project_id, u=user["id"])
    if not project:
        raise RecruitmentError(404, "PROJECT_NOT_FOUND", "项目不存在")
    if project.hidden_at or project.status == "draft" or (project.status == "ended" and data.status != "ended"):
        raise RecruitmentError(409, "PROJECT_STATE", "项目当前不能切换招募状态")
    if data.status == "published" and project.deadline <= datetime.now(timezone.utc):
        raise RecruitmentError(409, "RECRUITMENT_CLOSED", "招募已截止")
    if project.status != data.status:
        db.execute(text("UPDATE projects SET status=:status WHERE id=:p"),
                   {"status": data.status, "p":project.id})
        action = "resumed" if data.status == "published" else data.status
        record_event(db, project.id, user["id"], action)
    db.commit()
    return {"id":project.id,"status":data.status}


@router.get("")
def discover(direction: str = "", beginners: bool = False, max_hours: float = Query(40,ge=0.5,le=40),
             q: str = Query("",max_length=100), category: str = Query("",max_length=100),
             skill: str = Query("",max_length=100),
             status: Literal["published","paused","ended","closed","full","all"] = "published",
             page: int = Query(1,ge=1,le=100000), db:Session=Depends(db_session)):
    predicates = """r.min_hours<=:hours AND (NOT :beginners OR r.accepts_beginners)
                 AND (:skill='' OR EXISTS (SELECT 1 FROM unnest(r.required_skills) s WHERE lower(s)=lower(:skill)))"""
    if status == "published":
        predicates += " AND r.is_open AND r.remaining_capacity>0"
    state = {
        "published": "p.status='published' AND p.deadline>now()",
        "paused": "p.status='paused'",
        "ended": "p.status='ended'",
        "closed": "p.status='published' AND p.deadline<=now()",
        "full": f"p.status='published' AND p.deadline>now() AND NOT ({HAS_OPEN_ROLES})",
        "all": "p.status<>'draft'",
    }[status]
    # The dedicated filters already prove the recruitment state without a second availability lookup.
    status_field = PUBLIC_RECRUITMENT_STATUS if status == "all" else "CAST(:status AS text)"
    params = dict(hours=max_hours,beginners=beginners,direction=direction,offset=(page-1)*20,
                  q=q.strip(),category=category.strip(),skill=skill.strip(),status=status)
    projects = db.execute(text(f"""SELECT p.*, {status_field} AS recruitment_status
        FROM projects p WHERE p.hidden_at IS NULL AND ({state})
        AND (:direction='' OR direction=:direction) AND (:category='' OR category=:category)
        AND (:q='' OR position(lower(:q) in lower(p.title))>0 OR position(lower(:q) in lower(p.summary))>0
            OR position(lower(:q) in lower(p.goal))>0)
        AND EXISTS(SELECT 1 FROM {ROLES_WITH_REMAINING} r WHERE r.project_id=p.id AND {predicates})
        ORDER BY p.id DESC LIMIT 21 OFFSET :offset"""), params).mappings().all()
    items = attach_roles(db,projects[:20],predicates,params)
    return {"items":[p for p in items if p["roles"]],"has_more":len(projects)>20}

@router.get("/{project_id}")
def details(project_id:int, db:Session=Depends(db_session)):
    p = row(db, f"""SELECT p.*, {PUBLIC_RECRUITMENT_STATUS} AS recruitment_status FROM projects p
        WHERE p.id=:id AND {PUBLIC_PROJECT}""", id=project_id)
    if not p:
        raise HTTPException(404, "项目不存在")
    return attach_roles(db,[p])[0]


def public_recruitment_facts(db: Session, question: str, name: str, project_id: int | None):
    matches = "p.id=:project_id" if project_id is not None else """(
        position(lower(p.title) in lower(:question)) > 0
        OR (:name<>'' AND position(lower(:name) in lower(p.title)) > 0))"""
    # Read the public state and remaining places in one database snapshot.
    candidates = db.execute(text(f"""WITH matches AS (
        SELECT p.*, lower(p.title)=lower(:name) AS exact
        FROM projects p WHERE {PUBLIC_PROJECT} AND {matches}
        ORDER BY exact DESC,p.id DESC LIMIT 4
    )
    SELECT p.id,p.title,p.direction,p.goal,p.deadline,p.recruitment_revision,p.exact,
        {PUBLIC_RECRUITMENT_STATUS} AS recruitment_status,
        v.created_at AS terms_updated_at,statement_timestamp() AS checked_at,
        coalesce((SELECT jsonb_agg(jsonb_build_object(
            'id',r.id,'name',r.name,'min_hours',r.min_hours,'is_open',r.is_open,
            'remaining_capacity',r.remaining_capacity,'accepts_beginners',r.accepts_beginners,
            'prerequisites',r.prerequisites,'responsibilities',r.responsibilities,
            'required_skills',r.required_skills) ORDER BY r.id)
            FROM {ROLES_WITH_REMAINING} r WHERE r.project_id=p.id), '[]'::jsonb) AS roles
    FROM matches p LEFT JOIN recruitment_versions v
        ON v.project_id=p.id AND v.revision=p.recruitment_revision
    ORDER BY p.exact DESC,p.id DESC"""),
        {"question": question, "name": name, "project_id": project_id}).mappings().all()
    if candidates and candidates[0]["exact"]:
        candidates = [candidate for candidate in candidates if candidate["exact"]]
    return [dict(candidate) for candidate in candidates]
