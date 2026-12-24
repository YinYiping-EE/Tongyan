import asyncio
import json
import logging
import re
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Literal, NotRequired, TypedDict
from unicodedata import normalize

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context
from pydantic import Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from .accounts import identity
from .guest_search import charge_guest
from .article_index import indexed_content_available, semantic_excerpts
from .articles import (ExperienceQuestion, PUBLIC_ARTICLE, PUBLIC_FIELDS, PUBLIC_SOURCE,
                       relevant_excerpt, search_patterns, search_published_excerpts)
from .db import db_session, engine, row
from .embeddings import embed_texts
from .knowledge_model import general_answer, select_excerpts
from .model_gateway import MODEL_TIMEOUT, REDACTION, ModelRun, model_key, redact
from .projects import public_recruitment_facts


router = APIRouter()
logger = logging.getLogger(__name__)
ANSWER_TIMEOUT = MODEL_TIMEOUT
QUOTED_NAME = re.compile(r'“([^”]{3,60})”|「([^」]{3,60})」|"([^"\r\n]{3,60})"')
RECRUITMENT_QUESTION = re.compile(
    r"名额|空位|招募截止|报名截止|是否还在招|还在招募|还招人|还剩.*(?:人|个)|"
    r"\b(?:remaining places|open spots|vacancies|still recruiting|application deadline)\b", re.I
)
ROLE_QUESTION = re.compile(
    r"截止|所需基础|基础要求|需要(?:哪些|什么)(?:技能|基础)|每周|接收新手|"
    r"\b(?:deadline|prerequisites|hours per week|beginners welcome)\b", re.I,
)
LEARNING_QUESTION = re.compile(
    r"学到|学会|先学|能学|学什么|学哪些|学习顺序|学习路线|学习路径|怎么学|如何学|入门练习|如何入门|怎么入门|需要补|掌握哪些|"
    r"\b(?:what (?:can|will|should|do) I (?:need to )?learn|learn first|learning path|get started)\b", re.I,
)
FIT_QUESTION = re.compile(r"适合|合适|胜任|匹配度|能申请吗|够不够|能否申请|可以申请吗|\b(?:good fit|suitable|qualified|can I apply)\b", re.I)
PROJECT_REFERENCE = re.compile(r"(?:这个|该|本|整个)(?:项目|团队)|\b(?:this|the current|the whole) project\b", re.I)
ROLE_REFERENCE = re.compile(r"(?:这个|该|本)(?:岗位|角色)|\b(?:this|the current) role\b", re.I)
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


class ArticleQuestion(ExperienceQuestion):
    question: str = Field(default="", max_length=500)
    context_article_id: int | None = Field(default=None, ge=1, le=9223372036854775807)
    library_only: bool = False
    allow_general: bool = False
    lang: Literal["zh", "en"] = "zh"


class PreviousTurn(ExperienceQuestion):
    question: str = Field(default="", max_length=500)
    answer: str = Field(min_length=1, max_length=600)


class AnswerQuestion(ArticleQuestion):
    compose: bool = False
    previous_turn: PreviousTurn | None = None


class KnowledgeQuestion(ArticleQuestion):
    project_id: int | None = Field(default=None, ge=1, le=9223372036854775807)
    context_project_id: int | None = Field(default=None, ge=1, le=9223372036854775807)
    context_role_id: int | None = Field(default=None, ge=1, le=9223372036854775807)


class AnswerState(TypedDict):
    question: str
    article_id: int | None
    query: str
    sources: list[dict]
    compose: bool
    selections: NotRequired[list[dict]]
    items: list[dict]
    general_question: str
    general_answer: NotRequired[str | None]


@dataclass(frozen=True)
class AnswerContext:
    run: ModelRun = field(repr=False)
    key: str = field(repr=False)


def article_results(db, question, article_id, *, for_model=False, allow_general=False):
    if article_id is None:
        if question:
            items = search_published_excerpts(db, question, for_model=for_model)
        else:
            articles = db.execute(text(f"""SELECT {PUBLIC_FIELDS},v.body {PUBLIC_SOURCE}
                WHERE {PUBLIC_ARTICLE} ORDER BY v.updated_at DESC,a.id DESC LIMIT 3""")).mappings()
            items = []
            for article in articles:
                item = dict(article)
                item["excerpt"] = relevant_excerpt(item.pop("body"), [], for_model=for_model)
                items.append(item)
        result = {"kind": "articles", "items": items}
    else:
        article = row(db, f"""SELECT {PUBLIC_FIELDS},v.body {PUBLIC_SOURCE}
            WHERE a.id=:id AND {PUBLIC_ARTICLE}""", id=article_id)
        if not article:
            if allow_general and model_key():
                return {"kind": "articles", "items": [], "article_context_unavailable": True, "model_available": True}
            return {"kind": "unavailable", "article_context_unavailable": True}
        item = dict(article)
        patterns, _ = search_patterns(question)
        item["excerpt"] = relevant_excerpt(item.pop("body"), patterns, for_model=for_model)
        items = [item] if not question or for_model or any(re.search(pattern, item["excerpt"], re.I) for pattern in patterns) else []
        result = {"kind": "articles", "items": items,
                  "article_context": {"id": item["id"], "title": item["title"], "revision": item["revision"]}}
    if model_key() and (allow_general or items or article_id is not None or indexed_content_available(db, article_id)):
        result["model_available"] = True
    return result


def mentioned_roles(project, question, quoted_name=None):
    if quoted_name is not None:
        return [role["id"] for role in project["roles"] if role["name"].casefold() == quoted_name.casefold()]
    folded = question.casefold()
    return [role["id"] for role in project["roles"] if role["name"].casefold() in folded]


@router.post("/knowledge/search")
def search(data: KnowledgeQuestion, request: Request, response: Response, db: Session = Depends(db_session)):
    charge_guest(request, response, db)
    return resolve_question(data, db)


def resolve_question(data: KnowledgeQuestion, db: Session, *, for_model=False):
    options = {"for_model": for_model, "allow_general": data.allow_general}
    if not data.question or data.library_only:
        return article_results(db, data.question, data.context_article_id, **options)
    if data.context_article_id is not None and data.project_id is None:
        return article_results(db, data.question, data.context_article_id, **options)
    match = QUOTED_NAME.search(data.question)
    name = next((group.strip() for group in match.groups() if group), "") if match else data.question
    projects = public_recruitment_facts(db, data.question, name, data.project_id)
    project_reference = PROJECT_REFERENCE.search(data.question)
    learning = bool(LEARNING_QUESTION.search(data.question))
    fit = bool(FIT_QUESTION.search(data.question))
    role_follow_up = FOLLOW_UP.fullmatch(data.question) or ROLE_REFERENCE.search(data.question) or learning or fit
    follow_up = project_reference or role_follow_up
    recruitment = RECRUITMENT_QUESTION.search(data.question)
    if (not projects and data.project_id is None and data.context_project_id is not None
            and (follow_up or recruitment or ROLE_QUESTION.search(data.question))
            and not OTHER_PROJECT.search(data.question)):
        context = public_recruitment_facts(db, data.question, name, data.context_project_id)
        if context:
            if (follow_up and not match) or mentioned_roles(context[0], data.question, name if match else None):
                projects = context
        elif follow_up and not match:
            return ({**article_results(db, data.question, None, **options), "context_unavailable": True}
                    if data.allow_general else {"kind": "unavailable", "context_unavailable": True})
    if len(projects) == 1:
        project = projects[0]
        del project["exact"]
        role_ids = mentioned_roles(project, data.question, name) if match else []
        if not role_ids:
            role_ids = mentioned_roles(project, data.question)
        if not role_ids and (learning or fit):
            for subject in ("硬件", "软件", "前端", "后端", "设计", "测试"):
                if re.search(subject + r"(?:开发)?(?:岗|成员|方向|角色)", data.question):
                    role_ids = [role["id"] for role in project["roles"] if subject in role["name"]]
                    if role_ids:
                        break
        if (not role_ids and not match and role_follow_up and not project_reference
                and data.context_project_id == project["id"]):
            role_ids = [role["id"] for role in project["roles"] if role["id"] == data.context_role_id]
        result = {"kind": "recruitment", "project": project}
        if role_ids:
            result["role_ids"] = role_ids
        if learning or fit:
            result["guidance"] = {"learning": learning, "fit": fit}
        return result
    if projects:
        return {"kind": "projects", "items": [{"id": p["id"], "title": p["title"]} for p in projects]}
    if data.project_id is not None or ((follow_up or recruitment) and not data.allow_general):
        return {"kind": "unavailable"}
    return article_results(db, data.question, None, **options)


def answer_model_run():
    run = ModelRun()
    try:
        yield run
    finally:
        run.close()


@router.post("/knowledge/answer", responses={200: {"content": {"text/event-stream": {}}}})
def answer(data: AnswerQuestion, request: Request, user=Depends(identity), db: Session = Depends(db_session),
           run: ModelRun = Depends(answer_model_run)):
    streaming = "text/event-stream" in request.headers.get("accept", "")
    key = model_key()
    lookup = KnowledgeQuestion(**data.model_dump(exclude={"compose", "previous_turn"}))
    result = resolve_question(lookup, db, for_model=True) if key else None
    articles = result is not None and result["kind"] == "articles"
    sources = result["items"] if articles else []
    indexed = articles and indexed_content_available(db, data.context_article_id)
    db.rollback()
    question = redact(normalize("NFKC", data.question)).replace(REDACTION, " ").strip()
    if not data.question:
        question = ("What practical steps from the supplied material can a beginner take first? "
                    "Mention when each step applies." if data.lang == "en"
                    else "根据给出的经验文章，新手可以先做哪两件具体的事？请说明每条建议适合什么场景。")
    query = question if indexed else ""
    if data.compose and data.previous_turn and question and data.question:
        previous = data.previous_turn
        topic = redact(normalize("NFKC", previous.question))
        answer = redact(normalize("NFKC", previous.answer))
        if indexed:
            query = "\n".join(part for part in (question, topic or answer[:160]) if part)
        question = json.dumps({"current_question": question, "previous_question": topic,
                               "previous_answer": answer}, ensure_ascii=False)
    fallback = ""
    if key and data.compose and data.allow_general and (articles or data.context_article_id is not None):
        if question and data.question:
            fallback = question
        elif data.question:
            fallback = ("Ask the student to rephrase the question without personal identifiers." if data.lang == "en"
                        else "请引导用户去掉联系方式等个人信息后重新描述问题。")
        else:
            fallback = ("Give two practical starter tips for joining a campus project." if data.lang == "en"
                        else "给刚开始参加校园项目的学生两条可执行的入门建议。")
    state: AnswerState = {"question": question, "article_id": data.context_article_id,
                          "query": query, "sources": sources, "compose": data.compose, "items": [],
                          "general_question": fallback}
    if sources or query or fallback:
        run.start(user["id"], timeout=ANSWER_TIMEOUT)
    context = AnswerContext(run, key)
    if streaming:
        return StreamingResponse(answer_events(state, context),
                                 media_type="text/event-stream",
                                 headers={"X-Accel-Buffering": "no", "Vary": "Accept"})
    with tracing_context(enabled=False):
        result = answer_graph.invoke(state, context=context)
    return {"items": result["items"], **({"general_answer": result["general_answer"]} if result.get("general_answer") else {})}


def retrieve_sources(state: AnswerState, runtime: Runtime[AnswerContext]):
    runtime.stream_writer("searching")
    sources = state["sources"]
    vectors = embed_texts(runtime.context.key, runtime.context.run, [state["query"]])
    with Session(engine) as db:
        if vectors:
            semantic = semantic_excerpts(db, vectors[0], state["article_id"])
            if state["article_id"] is None:
                seen = {item["id"] for item in semantic}
                sources = semantic + [item for item in sources if item["id"] not in seen]
            else:
                seen = {item["excerpt"] for item in semantic}
                sources = semantic + [item for item in sources if item["excerpt"] not in seen]
        return {"sources": visible_excerpts(db, sources)[:3]}


def extract_quotes(state: AnswerState, runtime: Runtime[AnswerContext]):
    runtime.stream_writer("extracting")
    return {"selections": select_excerpts(runtime.context.key, runtime.context.run, state["sources"], state["question"],
                                          compose=state["compose"])}


def verify_sources(state: AnswerState):
    with Session(engine) as db:
        return {"items": verified_citations(db, state["selections"])}


def visible_excerpts(db, excerpts):
    if not excerpts:
        return []
    revisions = set(db.execute(text(f"""SELECT a.id,v.revision {PUBLIC_SOURCE}
        WHERE a.id=ANY(:ids) AND {PUBLIC_ARTICLE}"""), {"ids":[item["id"] for item in excerpts]}).tuples())
    return [item for item in excerpts if (item["id"], item["revision"]) in revisions]


def verified_citations(db, excerpts):
    if not excerpts:
        return []
    bodies = {(article_id, revision): body for article_id, revision, body in db.execute(text(f"""
        SELECT a.id,v.revision,v.body {PUBLIC_SOURCE}
        WHERE a.id=ANY(:ids) AND {PUBLIC_ARTICLE}
    """), {"ids": [item["id"] for item in excerpts]})}
    results = []
    for item in excerpts:
        body = bodies.get((item["id"], item["revision"]))
        if body is None:
            continue
        quote = item["excerpt"]
        # Search and index chunks collapse whitespace. Restore the original span
        # before returning a quotation, including any line breaks and indentation.
        if quote not in body:
            pattern = r"\s+".join(re.escape(part) for part in quote.split())
            match = re.search(pattern, body)
            if not match:
                continue
            quote = match.group()
        if redact(quote) == quote:
            results.append(dict(item, excerpt=quote))
    return results


def after_retrieval(state: AnswerState):
    return "extract" if state["sources"] else after_verification(state)


def after_verification(state: AnswerState):
    return "general" if state["general_question"] and not any(item.get("summary") for item in state["items"]) else END


def answer_without_sources(state: AnswerState, runtime: Runtime[AnswerContext]):
    runtime.stream_writer("answering")
    return {"general_answer": general_answer(runtime.context.key, runtime.context.run, state["general_question"])}


def first_step(state: AnswerState):
    return "retrieve" if state["query"] else after_retrieval(state)


answer_graph = (
    StateGraph(AnswerState, context_schema=AnswerContext)
    .add_node("retrieve", retrieve_sources)
    .add_node("extract", extract_quotes)
    .add_node("verify", verify_sources)
    .add_node("general", answer_without_sources)
    .add_conditional_edges(START, first_step, ["retrieve", "extract", "general", END])
    .add_conditional_edges("retrieve", after_retrieval, ["extract", "general", END])
    .add_edge("extract", "verify")
    .add_conditional_edges("verify", after_verification, ["general", END])
    .add_edge("general", END)
    .compile()
)


def answer_event(name, data):
    return f"event: {name}\ndata: {json.dumps(jsonable_encoder(data), ensure_ascii=False)}\n\n"


async def answer_events(state: AnswerState, context: AnswerContext):
    updates = asyncio.Queue()

    async def produce():
        try:
            with tracing_context(enabled=False):
                async with asyncio.timeout(context.run.remaining() if state["sources"] or state["query"] or state["general_question"] else ANSWER_TIMEOUT):
                    async for mode, update in answer_graph.astream(state, context=context,
                                                                  stream_mode=["custom", "updates"]):
                        if mode == "custom":
                            updates.put_nowait(("progress", {"stage": update}))
                        elif "verify" in update:
                            for item in update["verify"]["items"]:
                                updates.put_nowait(("source", {k: v for k, v in item.items() if k not in {"excerpt", "summary"}}))
                                updates.put_nowait(("delta", {k: v for k, v in item.items() if k in {"excerpt", "summary"}}))
                        elif "general" in update and (message := update["general"].get("general_answer")):
                            updates.put_nowait(("general", {"text": message}))
            updates.put_nowait(("done", {}))
        except TimeoutError:
            updates.put_nowait(("error", {"code": "ANSWER_TIMEOUT"}))
        except HTTPException as error:
            code = "ANSWER_TIMEOUT" if error.status_code == 504 else f"HTTP_{error.status_code}"
            updates.put_nowait(("error", {"code": code}))
        except Exception:
            logger.exception("Unable to stream a knowledge answer")
            updates.put_nowait(("error", {"code": "ANSWER_FAILED"}))

    worker = asyncio.create_task(produce())
    try:
        while True:
            try:
                name, data = await asyncio.wait_for(updates.get(), timeout=5)
            except TimeoutError:
                yield ": keep-alive\n\n"
                continue
            yield answer_event(name, data)
            if name in {"done", "error"}:
                return
    finally:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker
