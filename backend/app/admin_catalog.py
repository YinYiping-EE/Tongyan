"""Administrator lists, editing, and moderation for platform records."""
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query
from pydantic import AwareDatetime, Field, StrictBool, model_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import ai_usage
from .accounts import Username
from .articles import ArticleInput, add_version, set_public_version, write_article_version
from .db import db_session, row
from .moderation_access import admin_identity, log_moderation
from .projects import (DraftToken, Form, ProjectRevision, attach_roles, draft_token, require_current_draft,
                       write_project_revision)
from .recruitment import PUBLIC_RECRUITMENT_STATUS, RecruitmentError, lock_project, record_event
from .workspace import Profile, write_profile

router = APIRouter(prefix="/admin")
PAGE_SIZE = 20
Page = Annotated[int, Query(ge=1, le=100000)]
Search = Annotated[str, Query(max_length=100)]
RecordId = Annotated[int, Path(ge=1, le=9223372036854775807)]


def list_page(db, select, page, query, status, **params):
    records = db.execute(text(f"""SELECT * FROM ({select}) AS entry
        WHERE (:status='all' OR entry.state=:status) AND (
            :query='' OR entry.id::text=:query OR position(lower(:query) in lower(entry.search_text))>0)
        ORDER BY entry.id DESC LIMIT :limit OFFSET :offset"""),
        dict(status=status, query=query.strip(), limit=PAGE_SIZE+1, offset=(page-1)*PAGE_SIZE, **params)).mappings().all()
    return {"items": [{k: v for k, v in item.items() if k != "search_text"} for item in records[:PAGE_SIZE]],
            "has_more": len(records) > PAGE_SIZE}


class AccountStatus(Form):
    suspended: StrictBool


class AccountEdit(Form):
    username: Username
    expected_username: Username
    profile: Profile | None = None
    profile_updated_at: AwareDatetime | None


NonnegativeQuota = Annotated[int, Field(strict=True, ge=0, le=10000)]


class QuotaEdit(Form):
    daily_limit: NonnegativeQuota | None
    expected_limit: NonnegativeQuota | None
    used: NonnegativeQuota | None = None
    expected_used: NonnegativeQuota | None = None
    usage_date: date | None = None

    @model_validator(mode="after")
    def guard_usage_correction(self):
        if self.used is not None and (self.expected_used is None or self.usage_date is None):
            raise ValueError("调整今日用量需要当前用量和统计日期")
        return self


USER_FIELDS = """u.id,u.username,u.is_admin,u.suspended_at,p.display_name,u.ai_daily_limit,
    coalesce(d.used,0) AS ai_used,coalesce(u.ai_daily_limit,:ai_default) AS ai_limit,
    CASE WHEN u.is_admin THEN 'admin' WHEN u.suspended_at IS NOT NULL THEN 'suspended' ELSE 'active' END AS state"""
USER_SOURCE = """FROM users u LEFT JOIN profiles p ON p.user_id=u.id
    LEFT JOIN ai_daily_usage d ON d.user_id=u.id AND d.usage_day=:ai_date"""


@router.get("/users")
def users(status: Literal["all","active","suspended","admin"] = "all", q: Search = "",
          page: Page = 1, actor=Depends(admin_identity), db: Session = Depends(db_session)):
    return list_page(db, f"""SELECT {USER_FIELDS},concat_ws(' ',u.username,p.display_name) AS search_text
        {USER_SOURCE}""", page, q, status, ai_default=ai_usage.DAILY_LIMIT, ai_date=ai_usage.usage_day())


def lock_user(db, user_id):
    item = row(db, """SELECT id,username,is_admin,suspended_at,ai_daily_limit
        FROM users WHERE id=:id FOR NO KEY UPDATE""", id=user_id)
    if not item:
        raise RecruitmentError(404, "USER_NOT_FOUND", "账号不存在")
    return item


@router.get("/users/{user_id}")
def user_detail(user_id: RecordId, actor=Depends(admin_identity), db: Session = Depends(db_session)):
    today = ai_usage.usage_day()
    item = row(db, f"""SELECT {USER_FIELDS},
        CASE WHEN p.user_id IS NOT NULL THEN to_jsonb(p) END AS profile
        {USER_SOURCE} WHERE u.id=:id""", id=user_id, ai_date=today, ai_default=ai_usage.DAILY_LIMIT)
    if not item:
        raise RecruitmentError(404, "USER_NOT_FOUND", "账号不存在")
    return dict(item, ai_default=ai_usage.DAILY_LIMIT, usage_date=today)


@router.put("/users/{user_id}", status_code=204)
def edit_user(user_id: RecordId, data: AccountEdit,
              actor=Depends(admin_identity), db: Session = Depends(db_session)):
    target = lock_user(db, user_id)
    if target.username != data.expected_username:
        raise RecruitmentError(409, "ACCOUNT_CHANGED", "账号资料已有更新，请重新打开记录")
    username = data.username.lower()
    if target.is_admin and target.id != actor["id"] and username != target.username:
        raise RecruitmentError(409, "ADMIN_ACCOUNT_PROTECTED", "其他管理员的登录名由服务器维护")
    profile = row(db, "SELECT updated_at,contact FROM profiles WHERE user_id=:id", id=user_id)
    if data.profile and (profile.updated_at if profile else None) != data.profile_updated_at:
        raise RecruitmentError(409, "PROFILE_CHANGED", "个人资料已有更新，请重新打开记录")
    if username != target.username:
        try:
            db.execute(text("UPDATE users SET username=:name WHERE id=:id"), dict(id=user_id, name=username))
        except IntegrityError:
            db.rollback()
            raise RecruitmentError(409, "USERNAME_TAKEN", "账号名已使用") from None
    if data.profile:
        edited = data.profile
        if (edited.contact or None) != (profile.contact if profile else None) or edited.share_contact is not None:
            edited = edited.model_copy(update={"share_contact": False})
        write_profile(db, user_id, edited)
    if username != target.username or data.profile:
        log_moderation(db, actor["id"], "user", user_id, "account_edited", "updated")
    db.commit()


@router.put("/users/{user_id}/ai-quota", status_code=204)
def edit_quota(user_id: RecordId, data: QuotaEdit,
               actor=Depends(admin_identity), db: Session = Depends(db_session)):
    target = lock_user(db, user_id)
    if target.ai_daily_limit != data.expected_limit:
        raise RecruitmentError(409, "AI_QUOTA_CHANGED", "AI 额度已有更新，请重新打开记录")
    if data.used is not None:
        today = ai_usage.usage_day()
        current = row(db, "SELECT used FROM ai_daily_usage WHERE user_id=:id AND usage_day=:day",
                      id=user_id, day=today)
        if today != data.usage_date or (current.used if current else 0) != data.expected_used:
            raise RecruitmentError(409, "AI_USAGE_CHANGED", "今日用量已有变化，请重新打开记录")
        if data.used == 0:
            db.execute(text("DELETE FROM ai_daily_usage WHERE user_id=:id AND usage_day=:day"),
                       dict(id=user_id, day=today))
        else:
            db.execute(text("""INSERT INTO ai_daily_usage(user_id,usage_day,used) VALUES (:id,:day,:used)
                ON CONFLICT (user_id) DO UPDATE SET usage_day=excluded.usage_day,used=excluded.used"""),
                       dict(id=user_id, day=today, used=data.used))
    if data.daily_limit != target.ai_daily_limit:
        db.execute(text("UPDATE users SET ai_daily_limit=:limit WHERE id=:id"),
                   dict(id=user_id, limit=data.daily_limit))
    if data.daily_limit != target.ai_daily_limit or data.used is not None:
        result = f"limit={data.daily_limit if data.daily_limit is not None else 'default'}"
        if data.used is not None:
            result += f", used={data.used}, day={today.isoformat()}"
        log_moderation(db, actor["id"], "user", user_id, "ai_quota_edited", result)
    db.commit()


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
    item = row(db, f"""SELECT {PROJECT_FIELDS},p.summary,p.goal,p.expected_output,p.starts_at,p.ends_at,
        p.club_id,p.status,p.recruitment_revision
        {PROJECT_SOURCE} WHERE p.id=:id""", id=project_id)
    if not item:
        raise RecruitmentError(404, "PROJECT_NOT_FOUND", "项目不存在")
    detail = attach_roles(db, [item])[0]
    return dict(detail, draft_token=draft_token(detail) if item.status == "draft" else None)


class AdminProjectEdit(ProjectRevision):
    draft_token: DraftToken | None = None
    status: Literal["draft","published","paused","ended"]
    expected_status: Literal["draft","published","paused","ended"]


@router.put("/projects/{project_id}", status_code=204)
def edit_project(project_id: RecordId, data: AdminProjectEdit,
                 actor=Depends(admin_identity), db: Session = Depends(db_session)):
    project = lock_project(db, project_id)
    if project.recruitment_revision != data.revision or project.status != data.expected_status:
        raise RecruitmentError(409, "RECRUITMENT_REVISION_CONFLICT", "项目已有更新，请重新打开记录")
    if project.status == "draft":
        if not data.draft_token or data.status != "draft":
            raise RecruitmentError(409, "PROJECT_STATE", "编辑草稿需要最新草稿版本，发布请走项目发布流程")
        require_current_draft(db, project, data.draft_token)
    if ((data.status == "draft" and project.status != "draft")
            or (project.status == "ended" and data.status != "ended")):
        raise RecruitmentError(409, "PROJECT_STATE", "当前项目不能切换到所选状态")
    if data.club_id is not None and data.club_id != project.club_id and not row(db,
            "SELECT id FROM clubs WHERE id=:id AND active FOR SHARE", id=data.club_id):
        raise RecruitmentError(422, "CLUB_INACTIVE", "所选社团不存在或已停用")
    if data.status != project.status:
        if data.status == "published" and not row(db, "SELECT 1 WHERE :deadline>now()", deadline=data.deadline):
            raise RecruitmentError(409, "RECRUITMENT_CLOSED", "招募已截止")
        db.execute(text("UPDATE projects SET status=:status WHERE id=:id"), dict(id=project_id, status=data.status))
        record_event(db, project_id, actor["id"], "resumed" if data.status == "published" else data.status)
    write_project_revision(db, project, data, actor["id"], clear_summary=True)
    log_moderation(db, actor["id"], "project", project_id, "project_edited", "updated")
    db.commit()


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


class AdminArticleEdit(Form):
    content: ArticleInput
    version_id: int = Field(gt=0, le=9223372036854775807)
    latest_version_id: int = Field(gt=0, le=9223372036854775807)
    published_version_id: int | None = Field(gt=0, le=9223372036854775807)
    version_updated_at: AwareDatetime
    decision: Literal["draft", "publish"]


@router.put("/articles/{article_id}", status_code=204)
def edit_article(article_id: RecordId, data: AdminArticleEdit,
                 actor=Depends(admin_identity), db: Session = Depends(db_session)):
    article = row(db, "SELECT * FROM articles WHERE id=:id FOR UPDATE", id=article_id)
    if not article:
        raise RecruitmentError(404, "ARTICLE_NOT_FOUND", "文章不存在")
    versions = row(db, """SELECT (SELECT id FROM article_versions WHERE article_id=:a ORDER BY revision DESC LIMIT 1) AS latest,
        (SELECT id FROM article_versions WHERE article_id=:a AND status='in_review') AS pending""", a=article_id)
    source = row(db, "SELECT status,updated_at FROM article_versions WHERE article_id=:a AND id=:id",
                 a=article_id, id=data.version_id)
    if not source or data.version_id not in {versions.latest, versions.pending, article.published_version_id}:
        raise RecruitmentError(409, "ARTICLE_VERSION_CHANGED", "该版本已变化，请重新打开文章")
    if (source.updated_at != data.version_updated_at or versions.latest != data.latest_version_id
            or article.published_version_id != data.published_version_id):
        raise RecruitmentError(409, "ARTICLE_VERSION_CHANGED", "文章已有更新，请重新打开记录")
    if data.decision == "publish" and versions.pending not in {None, data.version_id}:
        raise RecruitmentError(409, "ARTICLE_REVIEW_CONFLICT", "请先处理待审核版本，或基于待审核版本编辑发布")
    if data.decision == "draft" and source.status == "draft":
        saved = write_article_version(db, data.version_id, data.content)
    else:
        saved = add_version(db, article_id, data.content)
    if data.decision == "publish":
        if versions.pending:
            db.execute(text("""UPDATE article_versions SET status='returned',reviewer_id=:actor,
                review_note='管理员已发布修订版',updated_at=clock_timestamp() WHERE id=:id"""),
                       dict(id=versions.pending, actor=actor["id"]))
            log_moderation(db, actor["id"], "article_version", versions.pending, "reviewed", "returned")
        set_public_version(db, article, saved.id)
        db.execute(text("""UPDATE article_versions SET status='published',reviewer_id=:actor,
            review_note='管理员发布修订版',updated_at=clock_timestamp() WHERE id=:id"""),
                   dict(id=saved.id, actor=actor["id"]))
    log_moderation(db, actor["id"], "article_version", saved.id, "article_edited",
                   "published" if data.decision == "publish" else "draft")
    db.commit()
