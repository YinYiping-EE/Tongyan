import re

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from .accounts import identity
from .article_index import indexed_content_available, semantic_excerpts
from .articles import ExperienceQuestion, PUBLIC_ARTICLE, PUBLIC_SOURCE, search_published_excerpts
from .db import db_session
from .embeddings import embed_texts
from .knowledge_model import select_excerpts
from .model_gateway import REDACTION, model_key, redact
from .projects import public_recruitment_facts


router = APIRouter()
QUOTED_NAME = re.compile(r'“([^”]{3,60})”|「([^」]{3,60})」|"([^"\r\n]{3,60})"')
RECRUITMENT_QUESTION = re.compile(
    r"名额|招募截止|报名截止|是否还在招|还在招募|还招人|还剩.*(?:人|个)|"
    r"\b(?:remaining places|open spots|vacancies|still recruiting|application deadline)\b", re.I
)
PROJECT_REFERENCE = re.compile(r"(?:这个|该|本)(?:项目|团队)|\b(?:this|the current) project\b", re.I)
FOLLOW_UP = re.compile(
    r"(?:(?:那(?:么)?|请问)[，,\s]*)?(?:"
    r"(?:还(?:剩|有))?(?:多少|几个|几名)?(?:个)?(?:名额|空位|岗位)|(?:名额|空位)(?:还)?(?:剩|有)多少|"
    r"(?:还)?(?:接收|接受|收)新手|新手能(?:参加|申请)|"
    r"(?:什么时候|哪天)截止|截止(?:日期|时间)?(?:是什么时候)?|"
    r"每周(?:至少|需要|要)?(?:投入)?(?:多少|几个|几)?(?:个)?(?:小时|时间)|"
    r"需要(?:什么|哪些)(?:技能|基础)|最低要求是什么|还招人|还在招募|项目目标是什么|"
    r"how many (?:places|spots)(?: are (?:left|available))?|(?:are there )?any (?:places|spots) left|"
    r"are beginners welcome|can beginners (?:join|apply)|does it accept beginners|"
    r"what(?: is|'s) the (?:application )?deadline|when (?:is the deadline|does recruitment close)|"
    r"how many hours per week|what (?:skills|experience)(?: do i need| (?:are|is) required)|"
    r"is it still recruiting)[\s？?。呢吗么呀!！]*", re.I
)
OTHER_PROJECT = re.compile(r"另一个|另外的|其他项目|别的项目|\b(?:another|other|different) project\b", re.I)


class KnowledgeQuestion(ExperienceQuestion):
    project_id: int | None = Field(default=None, ge=1, le=9223372036854775807)
    context_project_id: int | None = Field(default=None, ge=1, le=9223372036854775807)


@router.post("/knowledge/search")
def search(data: KnowledgeQuestion, db: Session = Depends(db_session)):
    match = QUOTED_NAME.search(data.question)
    name = next((group.strip() for group in match.groups() if group), "") if match else data.question
    projects = public_recruitment_facts(db, data.question, name, data.project_id)
    follow_up = FOLLOW_UP.fullmatch(data.question) or PROJECT_REFERENCE.search(data.question)
    if (not projects and data.project_id is None and data.context_project_id is not None
            and not match and follow_up and not OTHER_PROJECT.search(data.question)):
        projects = public_recruitment_facts(db, data.question, name, data.context_project_id)
        if not projects:
            return {"kind": "unavailable", "context_unavailable": True}
    if len(projects) == 1:
        project = projects[0]
        del project["exact"]
        return {"kind": "recruitment", "project": project}
    if projects:
        return {"kind": "projects", "items": [{"id": p["id"], "title": p["title"]} for p in projects]}
    if data.project_id is not None or follow_up or RECRUITMENT_QUESTION.search(data.question):
        return {"kind": "unavailable"}
    items = search_published_excerpts(db, data.question)
    result = {"kind": "articles", "items": items}
    if model_key() and (items or indexed_content_available(db)):
        result["model_available"] = True
    return result


@router.post("/knowledge/answer")
def answer(data: ExperienceQuestion, user=Depends(identity), db: Session = Depends(db_session)):
    key = model_key()
    if not key:
        return {"items": []}
    result = search(KnowledgeQuestion(question=data.question), db)
    if result["kind"] != "articles":
        return {"items": []}
    sources = result["items"]
    indexed = indexed_content_available(db)
    db.rollback()
    query = redact(data.question).replace(REDACTION, " ").strip()
    if indexed and query:
        vectors = embed_texts(key, user["id"], [query])
        if vectors:
            semantic = semantic_excerpts(db, vectors[0])
            semantic_ids = {item["id"] for item in semantic}
            sources = semantic + [item for item in sources if item["id"] not in semantic_ids]
        sources = visible_excerpts(db, sources)[:3]
        db.rollback()
    selections = select_excerpts(key, user["id"], sources)
    return {"items": visible_excerpts(db, selections)}


def visible_excerpts(db, excerpts):
    if not excerpts:
        return []
    revisions = set(db.execute(text(f"""SELECT a.id,v.revision {PUBLIC_SOURCE}
        WHERE a.id=ANY(:ids) AND {PUBLIC_ARTICLE}"""), {"ids":[item["id"] for item in excerpts]}).tuples())
    return [item for item in excerpts if (item["id"], item["revision"]) in revisions]
