from typing import Literal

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


class ArticleInput(Form):
    title: str = Field(min_length=5, max_length=80)
    direction: Short
    stage: Short
    body: str = Field(min_length=100,max_length=20000)
    source: Description
    authorization: Description
    source_url: AnyHttpUrl | None = Field(default=None,max_length=2048)


class ReviewInput(Form):
    decision: Literal["publish", "return"]
    note: Description


PUBLIC_FIELDS = """a.id,a.author_id,coalesce(p.display_name,u.username) AS author_name,
    v.revision,v.title,v.direction,v.stage,v.source,v.source_url,v."authorization",v.updated_at"""
PUBLIC_SOURCE = """FROM articles a JOIN article_versions v ON v.id=a.published_version_id
    JOIN users u ON u.id=a.author_id LEFT JOIN profiles p ON p.user_id=u.id"""


@router.get("/articles")
def directory(direction: str = "", stage: str = "", q: str = Query("",max_length=100),
              page: int = Query(1,ge=1,le=100000), db: Session = Depends(db_session)):
    articles = db.execute(text(f"SELECT {PUBLIC_FIELDS} {PUBLIC_SOURCE}" + """
        WHERE a.hidden_at IS NULL AND v.status='published' AND (:d='' OR v.direction=:d)
        AND (:s='' OR v.stage=:s) AND (:q='' OR position(lower(:q) in lower(v.title))>0)
        ORDER BY v.updated_at DESC,a.id DESC LIMIT 21 OFFSET :offset"""),
        dict(d=direction,s=stage,q=q.strip(),offset=(page-1)*20)).mappings().all()
    return {"items":[dict(article) for article in articles[:20]],"has_more":len(articles)>20}


@router.get("/articles/{article_id}")
def details(article_id: int, db: Session = Depends(db_session)):
    article = row(db, f"SELECT {PUBLIC_FIELDS},v.body {PUBLIC_SOURCE}" + """
                  WHERE a.id=:id AND a.hidden_at IS NULL AND v.status='published'""", id=article_id)
    if not article:
        raise RecruitmentError(404,"ARTICLE_NOT_FOUND","文章不存在")
    return dict(article)


def add_version(db, article_id, data):
    return row(db, """INSERT INTO article_versions(article_id,revision,title,direction,stage,
                      body,source,source_url,"authorization")
        VALUES (:a,(SELECT coalesce(max(revision),0)+1 FROM article_versions WHERE article_id=:a),
        :title,:direction,:stage,:body,:source,:source_url,:authorization) RETURNING *""",
        a=article_id,**data.model_dump(mode="json"))


def author_lock(db, article_id, author_id):
    article = row(db, "SELECT * FROM articles WHERE id=:a AND author_id=:u FOR UPDATE",
                  a=article_id,u=author_id)
    if not article:
        raise RecruitmentError(404,"ARTICLE_NOT_FOUND","文章不存在")
    return article


@router.post("/articles", status_code=201)
def create_article(data: ArticleInput, user=Depends(identity), db: Session = Depends(db_session)):
    article = row(db,"INSERT INTO articles(author_id) VALUES (:u) RETURNING id",u=user["id"])
    version = add_version(db,article.id,data)
    db.commit()
    return dict(version)


@router.get("/me/articles")
def author_articles(user=Depends(identity), db: Session = Depends(db_session)):
    versions = db.execute(text("""SELECT v.id,v.article_id,v.revision,v.title,v.status,v.review_note,v.updated_at,
        a.published_version_id,a.hidden_at FROM article_versions v JOIN articles a ON a.id=v.article_id
        WHERE a.author_id=:u ORDER BY v.article_id DESC,v.revision DESC"""), {"u":user["id"]}).mappings()
    return {"items":[dict(version) for version in versions]}


@router.get("/me/article-versions/{version_id}")
def author_version(version_id: int, user=Depends(identity), db: Session = Depends(db_session)):
    version = row(db,"""SELECT v.* FROM article_versions v JOIN articles a ON a.id=v.article_id
                  WHERE v.id=:v AND a.author_id=:u""",v=version_id,u=user["id"])
    if not version:
        raise RecruitmentError(404,"VERSION_NOT_FOUND","版本不存在")
    return dict(version)


@router.post("/articles/{article_id}/versions", status_code=201)
def create_version(article_id: int, data: ArticleInput, user=Depends(identity), db: Session = Depends(db_session)):
    author_lock(db,article_id,user["id"])
    version = add_version(db,article_id,data)
    db.commit()
    return dict(version)


def version_for_author_update(db, version_id, user_id):
    target = row(db, """SELECT v.article_id FROM article_versions v JOIN articles a ON a.id=v.article_id
                     WHERE v.id=:v AND a.author_id=:u""",v=version_id,u=user_id)
    if not target:
        raise RecruitmentError(404,"VERSION_NOT_FOUND","版本不存在")
    article = author_lock(db,target.article_id,user_id)
    version = row(db,"SELECT * FROM article_versions WHERE id=:v",v=version_id)
    return article,version


@router.put("/article-versions/{version_id}")
def edit_version(version_id: int, data: ArticleInput, user=Depends(identity), db: Session = Depends(db_session)):
    _,version = version_for_author_update(db,version_id,user["id"])
    if version.status != "draft":
        raise RecruitmentError(409,"ARTICLE_VERSION_STATE","仅草稿可编辑，退回后请创建修订版本")
    updated = row(db, """UPDATE article_versions SET title=:title,direction=:direction,stage=:stage,
        body=:body,source=:source,source_url=:source_url,"authorization"=:authorization,
        updated_at=clock_timestamp() WHERE id=:v RETURNING *""",v=version_id,**data.model_dump(mode="json"))
    db.commit()
    return dict(updated)


@router.post("/article-versions/{version_id}/submit")
def submit_version(version_id: int, user=Depends(identity), db: Session = Depends(db_session)):
    article,version = version_for_author_update(db,version_id,user["id"])
    if version.status == "in_review":
        return dict(version)
    if version.status != "draft":
        raise RecruitmentError(409,"ARTICLE_VERSION_STATE","仅草稿可提交审核")
    newer = row(db,"""SELECT id FROM article_versions WHERE article_id=:a
        AND (status='in_review' OR (revision>:r AND status IN ('published','superseded','returned')))""",
        a=article.id,r=version.revision)
    if newer:
        raise RecruitmentError(409,"ARTICLE_REVIEW_CONFLICT","已有版本送审或已审核更新版本")
    submitted = row(db, """UPDATE article_versions SET status='in_review',updated_at=clock_timestamp()
        WHERE id=:v RETURNING *""",v=version_id)
    log_moderation(db,user["id"],"article_version",version_id,"submitted","in_review")
    db.commit()
    return dict(submitted)


@router.get("/admin/article-versions")
def review_queue(page: int = Query(1,ge=1,le=100000), user=Depends(admin_identity),
                 db: Session = Depends(db_session)):
    versions = db.execute(text("""SELECT v.*,a.author_id FROM article_versions v JOIN articles a ON a.id=v.article_id
        WHERE v.status='in_review' ORDER BY v.updated_at,v.id LIMIT 21 OFFSET :offset"""),
        {"offset":(page-1)*20}).mappings().all()
    return {"items":[dict(version) for version in versions[:20]],"has_more":len(versions)>20}


@router.post("/article-versions/{version_id}/review")
def review(version_id: int, data: ReviewInput, user=Depends(admin_identity),
           db: Session = Depends(db_session)):
    article = row(db,"""SELECT a.* FROM articles a JOIN article_versions v ON v.article_id=a.id
                  WHERE v.id=:v FOR UPDATE OF a""",v=version_id)
    if not article:
        raise RecruitmentError(404,"VERSION_NOT_FOUND","版本不存在")
    version = row(db,"SELECT * FROM article_versions WHERE id=:v",v=version_id)
    if version.status != "in_review":
        raise RecruitmentError(409,"ARTICLE_VERSION_STATE","该版本不在审核队列中")
    publish = data.decision == "publish"
    status = "published" if publish else "returned"
    if publish:
        if article.published_version_id is not None:
            db.execute(text("UPDATE article_versions SET status='superseded' WHERE id=:v"),
                       {"v":article.published_version_id})
        db.execute(text("UPDATE articles SET published_version_id=:v,hidden_at=NULL WHERE id=:a"),
                   dict(v=version_id,a=article.id))
    saved = row(db, """UPDATE article_versions SET status=:s, review_note=:n,reviewer_id=:u,
                  updated_at=clock_timestamp() WHERE id=:v RETURNING *""",
                s=status,n=data.note,u=user["id"],v=version_id)
    log_moderation(db,user["id"],"article_version",version_id,"reviewed",status)
    db.commit()
    return dict(saved)
