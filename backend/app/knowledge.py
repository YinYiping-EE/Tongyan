import re

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy.orm import Session

from .articles import ExperienceQuestion, search_published_excerpts
from .db import db_session
from .projects import public_recruitment_facts


router = APIRouter()
QUOTED_NAME = re.compile(r'“([^”]{3,60})”|「([^」]{3,60})」|"([^"\r\n]{3,60})"')
RECRUITMENT_QUESTION = re.compile(
    r"名额|招募截止|报名截止|是否还在招|还在招募|还招人|还剩.*(?:人|个)|"
    r"\b(?:remaining places|open spots|vacancies|still recruiting|application deadline)\b", re.I
)


class KnowledgeQuestion(ExperienceQuestion):
    project_id: int | None = Field(default=None, ge=1, le=9223372036854775807)


@router.post("/knowledge/search")
def search(data: KnowledgeQuestion, db: Session = Depends(db_session)):
    match = QUOTED_NAME.search(data.question)
    name = next((group.strip() for group in match.groups() if group), "") if match else data.question
    projects = public_recruitment_facts(db, data.question, name, data.project_id)
    if len(projects) == 1:
        project = projects[0]
        del project["exact"]
        return {"kind": "recruitment", "project": project}
    if projects:
        return {"kind": "projects", "items": [{"id": p["id"], "title": p["title"]} for p in projects]}
    if data.project_id is not None or RECRUITMENT_QUESTION.search(data.question):
        return {"kind": "unavailable"}
    return {"kind": "articles", "items": search_published_excerpts(db, data.question)}
