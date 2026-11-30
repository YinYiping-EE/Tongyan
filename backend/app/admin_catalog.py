"""Administrator lists and reversible moderation actions for platform records."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query
from pydantic import StrictBool
from sqlalchemy import text
from sqlalchemy.orm import Session

from .db import db_session, row
from .moderation_access import admin_identity, log_moderation
from .projects import Form, attach_roles
from .recruitment import PUBLIC_RECRUITMENT_STATUS, RecruitmentError

router = APIRouter(prefix="/admin")
PAGE_SIZE = 20
Page = Annotated[int, Query(ge=1, le=100000)]
Search = Annotated[str, Query(max_length=100)]
RecordId = Annotated[int, Path(ge=1, le=9223372036854775807)]


def list_page(db, select, page, query, status):
    records = db.execute(text(f"""SELECT * FROM ({select}) AS entry
        WHERE (:status='all' OR entry.state=:status) AND (
            :query='' OR entry.id::text=:query OR position(lower(:query) in lower(entry.search_text))>0)
        ORDER BY entry.id DESC LIMIT :limit OFFSET :offset"""),
        dict(status=status, query=query.strip(), limit=PAGE_SIZE+1, offset=(page-1)*PAGE_SIZE)).mappings().all()
    return {"items": [{k: v for k, v in item.items() if k != "search_text"} for item in records[:PAGE_SIZE]],
            "has_more": len(records) > PAGE_SIZE}


class AccountStatus(Form):
    suspended: StrictBool


@router.get("/users")
def users(status: Literal["all","active","suspended","admin"] = "all", q: Search = "",
          page: Page = 1, actor=Depends(admin_identity), db: Session = Depends(db_session)):
    return list_page(db, """SELECT u.id,u.username,u.is_admin,u.suspended_at,p.display_name,
        CASE WHEN u.is_admin THEN 'admin' WHEN u.suspended_at IS NOT NULL THEN 'suspended' ELSE 'active' END AS state,
        concat_ws(' ',u.username,p.display_name) AS search_text
        FROM users u LEFT JOIN profiles p ON p.user_id=u.id""", page, q, status)


@router.put("/users/{user_id}/status", status_code=204)
def account_status(data: AccountStatus, user_id: RecordId,
                   actor=Depends(admin_identity), db: Session = Depends(db_session)):
    target = row(db, "SELECT id,is_admin,suspended_at FROM users WHERE id=:id FOR UPDATE", id=user_id)
    if not target:
        raise RecruitmentError(404, "USER_NOT_FOUND", "账号不存在")
    if target.is_admin:
        raise RecruitmentError(409, "ADMIN_ACCOUNT_PROTECTED", "管理员账号由服务器维护")
    if data.suspended == (target.suspended_at is not None):
        return
    db.execute(text("""UPDATE users SET suspended_at=CASE WHEN :suspended THEN clock_timestamp() ELSE NULL END
        WHERE id=:id"""), dict(id=user_id, suspended=data.suspended))
    if data.suspended:
        db.execute(text("DELETE FROM sessions WHERE user_id=:id"), dict(id=user_id))
        log_moderation(db, actor["id"], "user", user_id, "account_suspended", "suspended")
    else:
        log_moderation(db, actor["id"], "user", user_id, "account_reactivated", "active")
    db.commit()


PROJECT_FIELDS = f"""p.id,p.title,p.owner_id,u.username AS owner_name,p.direction,p.category,p.deadline,p.hidden_at,
    CASE WHEN p.hidden_at IS NOT NULL THEN 'hidden' ELSE {PUBLIC_RECRUITMENT_STATUS} END AS state,
    CASE WHEN p.status='draft' THEN 'draft' ELSE {PUBLIC_RECRUITMENT_STATUS} END AS recruitment_state"""
PROJECT_SOURCE = "FROM projects p JOIN users u ON u.id=p.owner_id"


@router.get("/projects")
def projects(status: Literal["all","draft","published","paused","ended","closed","full","hidden"] = "all",
             q: Search = "", page: Page = 1, actor=Depends(admin_identity), db: Session = Depends(db_session)):
    return list_page(db, f"""SELECT {PROJECT_FIELDS},
        concat_ws(' ',p.title,u.username,p.direction,p.category) AS search_text {PROJECT_SOURCE}""", page, q, status)


@router.get("/projects/{project_id}")
def project(project_id: RecordId, actor=Depends(admin_identity), db: Session = Depends(db_session)):
    item = row(db, f"""SELECT {PROJECT_FIELDS},p.summary,p.goal,p.expected_output,p.starts_at,p.ends_at
        {PROJECT_SOURCE} WHERE p.id=:id""", id=project_id)
    if not item:
        raise RecruitmentError(404, "PROJECT_NOT_FOUND", "项目不存在")
    return attach_roles(db, [item])[0]


ARTICLE_FIELDS = """a.id,a.author_id,u.username AS author_name,a.hidden_at,a.published_version_id,
    pending.id AS pending_version_id,latest.id AS latest_version_id,
    coalesce(pending.title,latest.title) AS title,
    coalesce(pending.direction,latest.direction) AS direction,
    coalesce(pending.updated_at,latest.updated_at,a.created_at) AS updated_at,
    CASE WHEN a.hidden_at IS NOT NULL THEN 'hidden' WHEN pending.id IS NOT NULL THEN 'in_review'
         WHEN a.published_version_id IS NOT NULL THEN 'published' ELSE coalesce(latest.status,'draft') END AS state"""
ARTICLE_SOURCE = """FROM articles a JOIN users u ON u.id=a.author_id
    LEFT JOIN article_versions current ON current.id=a.published_version_id
    LEFT JOIN article_versions pending ON pending.article_id=a.id AND pending.status='in_review'
    LEFT JOIN LATERAL (SELECT id, title, direction, status, updated_at FROM article_versions
        WHERE article_id=a.id ORDER BY revision DESC LIMIT 1) latest ON true"""


@router.get("/articles")
def articles(status: Literal["all","draft","in_review","published","returned","hidden"] = "all",
             q: Search = "", page: Page = 1, actor=Depends(admin_identity), db: Session = Depends(db_session)):
    return list_page(db, f"""SELECT {ARTICLE_FIELDS},
        concat_ws(' ',pending.title,current.title,latest.title,u.username) AS search_text {ARTICLE_SOURCE}""",
        page, q, status)


@router.get("/articles/{article_id}")
def article(article_id: RecordId, actor=Depends(admin_identity), db: Session = Depends(db_session)):
    item = row(db, f"SELECT {ARTICLE_FIELDS} {ARTICLE_SOURCE} WHERE a.id=:id", id=article_id)
    if not item:
        raise RecruitmentError(404, "ARTICLE_NOT_FOUND", "文章不存在")
    versions = db.execute(text("""SELECT id,revision,title,direction,stage,status,body,source,source_url,
        "authorization",review_note,updated_at FROM article_versions
        WHERE article_id=:id AND id IN (:latest,:pending,:published) ORDER BY revision DESC"""),
        dict(id=article_id, latest=item.latest_version_id, pending=item.pending_version_id,
             published=item.published_version_id)).mappings()
    return dict(item, versions=[dict(version) for version in versions])
