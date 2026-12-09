import re
from typing import Literal
from unicodedata import normalize

from fastapi import APIRouter, Depends, Query
from pydantic import AnyHttpUrl, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from .accounts import identity
from .db import db_session, row
from .model_gateway import redact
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


class ExperienceQuestion(Form):
    question: str = Field(min_length=1, max_length=500)


PUBLIC_FIELDS = """a.id,a.author_id,coalesce(p.display_name,u.username) AS author_name,
    v.revision,v.title,v.direction,v.stage,v.source,v.source_url,v."authorization",v.updated_at"""
PUBLIC_SOURCE = """FROM articles a JOIN article_versions v ON v.id=a.published_version_id
    JOIN users u ON u.id=a.author_id LEFT JOIN profiles p ON p.user_id=u.id"""
PUBLIC_ARTICLE = "a.hidden_at IS NULL AND v.status='published'"

QUESTION_FILLER = re.compile(
    r"请问|第一次|零基础|想参加|准备什么|怎么开始|怎么做|怎么|如何|需要|哪些|什么|可以|应该|"
    r"项目|新手|入门|经验|参加|加入|[我你它这那是的了呢吗呀个可要]"
)
ENGLISH_FILLER = set("a an and are as at be can do for from how i in is it me my of on or should that the to "
                     "what when where which with would you your beginner beginners experience first get join "
                     "project projects start work prepare".split())
TOPIC_TERMS = {
    "ai": ("人工智能", "机器学习", "科研", "数据", "标注", "ai", "data", "research", "annotation", "python"),
    "web": ("网页", "网站", "前端", "后端", "web", "frontend", "backend"),
    "hardware": ("硬件", "嵌入式", "单片机", "传感器", "板卡", "embedded", "hardware"),
}


def search_patterns(question: str) -> tuple[list[str], str]:
    question = normalize("NFKC", question).lower()
    words = re.findall(r"[a-z][a-z0-9]*", question)
    cjk_phrases = re.findall(r"[\u3400-\u9fff]{2,}", QUESTION_FILLER.sub(" ", question))
    tokens = dict.fromkeys(word for word in words if word not in ENGLISH_FILLER and len(word) >= 2)
    for size in (3, 2):
        for phrase in cjk_phrases:
            tokens.update(dict.fromkeys(phrase[i:i+size] for i in range(len(phrase)-size+1)))
    topics = [key for key, names in TOPIC_TERMS.items()
              if any(name in (words if name.isascii() else question) for name in names)]
    focus = topics[0] if len(topics) == 1 else ""
    # Patterns contain only words formed above, with ASCII word boundaries where needed.
    patterns = [f"(^|[^a-z0-9]){token}($|[^a-z0-9])" if token.isascii() else token
                for token in list(tokens)[:24]]
    return patterns, focus


def relevant_excerpt(body: str, patterns: list[str], *, for_model=False) -> str:
    if for_model:
        body = redact(body)
    paragraphs = [" ".join(paragraph.split()) for paragraph in body.splitlines() if paragraph.strip()]
    matchers = [re.compile(pattern, re.IGNORECASE) for pattern in patterns]
    paragraph = max(paragraphs, key=lambda value: sum(bool(pattern.search(value)) for pattern in matchers), default="")
    limit = 210
    last_start = max(0, len(paragraph) - limit)
    starts = {0, last_start}
    for pattern in matchers:
        if match := pattern.search(paragraph):
            starts.add(min(last_start, max(0, match.start() - 45)))
    # Keep short paragraphs intact. For longer paragraphs, prefer the window covering more distinct terms.
    start = min(starts, key=lambda offset: (
        -sum(bool(pattern.search(paragraph, offset, offset + limit)) for pattern in matchers), offset,
    ))
    end = start + limit
    excerpt = paragraph[start:end].strip()
    if for_model:
        return excerpt
    return ("…" if start else "") + excerpt + ("…" if end < len(paragraph) else "")


@router.get("/articles")
def directory(direction: str = "", stage: str = "", q: str = Query("",max_length=100),
              page: int = Query(1,ge=1,le=100000), db: Session = Depends(db_session)):
    articles = db.execute(text(f"""SELECT {PUBLIC_FIELDS} {PUBLIC_SOURCE}
        WHERE {PUBLIC_ARTICLE} AND (:d='' OR v.direction=:d)
        AND (:s='' OR v.stage=:s) AND (:q='' OR position(lower(:q) in lower(v.title))>0)
        ORDER BY v.updated_at DESC,a.id DESC LIMIT 21 OFFSET :offset"""),
        dict(d=direction,s=stage,q=q.strip(),offset=(page-1)*20)).mappings().all()
    return {"items":[dict(article) for article in articles[:20]],"has_more":len(articles)>20}


@router.post("/articles/search")
def search(data: ExperienceQuestion, db: Session = Depends(db_session)):
    return {"items": search_published_excerpts(db, data.question)}


def search_published_excerpts(db: Session, question: str, *, for_model=False):
    patterns, focus = search_patterns(question)
    if not patterns:
        return []
    articles = db.execute(text(f"""SELECT {PUBLIC_FIELDS},v.body {PUBLIC_SOURCE}
        CROSS JOIN LATERAL (
            SELECT count(*) FILTER(WHERE v.title ~* pattern) AS title_hits,
                   count(*) FILTER(WHERE v.body ~* pattern) AS body_hits
            FROM unnest(CAST(:patterns AS text[])) AS terms(pattern)
        ) AS hits
        WHERE {PUBLIC_ARTICLE}
            AND (title_hits > 0 OR body_hits > 0 OR v.direction=:focus)
        ORDER BY (2*title_hits + body_hits + 2*(v.direction=:focus)::int) DESC,
                 v.updated_at DESC,a.id DESC LIMIT 3"""),
        {"patterns": patterns, "focus": focus}).mappings()
    results = []
    for article in articles:
        result = dict(article)
        result["excerpt"] = relevant_excerpt(result.pop("body"), patterns, for_model=for_model)
        results.append(result)
    return results


@router.get("/articles/{article_id}")
def details(article_id: int, db: Session = Depends(db_session)):
    article = row(db, f"SELECT {PUBLIC_FIELDS},v.body {PUBLIC_SOURCE} WHERE a.id=:id AND {PUBLIC_ARTICLE}",
                  id=article_id)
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
    updated = write_article_version(db, version_id, data)
    db.commit()
    return dict(updated)


def write_article_version(db, version_id, data):
    return row(db, """UPDATE article_versions SET title=:title,direction=:direction,stage=:stage,
        body=:body,source=:source,source_url=:source_url,"authorization"=:authorization,
        updated_at=clock_timestamp() WHERE id=:v RETURNING *""",v=version_id,**data.model_dump(mode="json"))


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
        set_public_version(db, article, version_id, restore_visibility=True)
    saved = row(db, """UPDATE article_versions SET status=:s, review_note=:n,reviewer_id=:u,
                  updated_at=clock_timestamp() WHERE id=:v RETURNING *""",
                s=status,n=data.note,u=user["id"],v=version_id)
    log_moderation(db,user["id"],"article_version",version_id,"reviewed",status)
    db.commit()
    return dict(saved)


def set_public_version(db, article, version_id, *, restore_visibility=False):
    if article.published_version_id is not None:
        db.execute(text("UPDATE article_versions SET status='superseded' WHERE id=:v"),
                   {"v":article.published_version_id})
    db.execute(text("""UPDATE articles SET published_version_id=:v,
        hidden_at=CASE WHEN :restore THEN NULL ELSE hidden_at END WHERE id=:a"""),
               dict(v=version_id,a=article.id,restore=restore_visibility))
