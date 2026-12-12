from datetime import datetime, timezone
from graphlib import CycleError, TopologicalSorter
from hashlib import sha256
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import AnyHttpUrl, AwareDatetime, Field, field_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from .accounts import identity
from .db import db_session, row
from .model_gateway import model_key, redact
from .projects import Description, Form
from .recruitment import RecruitmentError
from .task_drafts import DraftRequest, MAX_MEMBERS, propose_tasks
from .task_risks import choose_actions, risk_snapshot
from .team_access import team_access

router = APIRouter()


class Versioned(Form):
    version: int = Field(gt=0)


class TaskInput(Form):
    title: str = Field(min_length=2, max_length=60)
    deliverable: Description
    criteria: Description
    deadline: AwareDatetime
    assignee_membership_id: int = Field(gt=0)
    prerequisite_ids: list[int] = Field(default_factory=list, max_length=100)

    @field_validator("prerequisite_ids")
    @classmethod
    def valid_ids(cls, values):
        if any(item <= 0 for item in values) or len(set(values)) != len(values):
            raise ValueError("前置任务编号必须为不同的正整数")
        return values


class BatchTaskInput(TaskInput):
    draft_id: int = Field(ge=1, le=10)
    draft_prerequisites: list[int] = Field(default_factory=list, max_length=9)


class TaskBatch(Form):
    request_id: UUID
    tasks: list[BatchTaskInput] = Field(min_length=1, max_length=10)


class TaskEdit(TaskInput, Versioned):
    pass


class Submission(Versioned):
    output_url: AnyHttpUrl

    @field_validator("output_url", mode="before")
    @classmethod
    def check_length(cls, value):
        if isinstance(value, str) and len(value) > 2048:
            raise ValueError("链接长度不能超过 2048 字符")
        return value


class Review(Versioned):
    decision: Literal["approve", "return"]
    note: Description


TASK_SELECT = """SELECT t.*, coalesce(
    (SELECT array_agg(d.prerequisite_id ORDER BY d.prerequisite_id)
     FROM task_dependencies d WHERE d.task_id=t.id), ARRAY[]::bigint[]) AS prerequisite_ids,
    t.status<>'completed' AND t.deadline<clock_timestamp() AS overdue,
    t.status<>'completed' AND t.assignee_membership_id IS NULL AS needs_reassignment,
    coalesce(assignee_profile.display_name, assignee_user.username) AS assignee_name,
    assignee.left_at IS NOT NULL AS assignee_departed,
    coalesce(
      (SELECT array_agg(d.prerequisite_id ORDER BY d.prerequisite_id)
       FROM task_dependencies d JOIN team_tasks p ON p.id=d.prerequisite_id
       WHERE d.task_id=t.id AND p.status<>'completed'), ARRAY[]::bigint[]) AS unfinished_prerequisite_ids
    FROM team_tasks t
    LEFT JOIN memberships assignee ON assignee.id=t.assignee_membership_id AND assignee.project_id=t.project_id
    LEFT JOIN users assignee_user ON assignee_user.id=assignee.user_id
    LEFT JOIN profiles assignee_profile ON assignee_profile.user_id=assignee.user_id"""


def task_view(db, task_id):
    return dict(row(db, TASK_SELECT + " WHERE t.id=:id", id=task_id))


def task_access(db, task_id, user_id, *, owner=False, write=False):
    target = row(db, """SELECT t.project_id FROM team_tasks t JOIN memberships m ON m.project_id=t.project_id
        WHERE t.id=:id AND m.user_id=:u AND m.left_at IS NULL""", id=task_id, u=user_id)
    if not target:
        raise RecruitmentError(404, "TASK_NOT_FOUND", "任务不存在")
    project, member = team_access(db, target.project_id, user_id, owner=owner, write=write)
    return project, member, task_view(db, task_id)


def require_version(record, version):
    if record["version"] != version:
        raise RecruitmentError(409, "VERSION_CONFLICT", "记录已更新，请刷新后重试")


def record_task(db, task_id, actor_id, action, before_state=None, note=None):
    # Capture the stored row after mutation. The previous payload is saved by the caller.
    db.execute(text("""INSERT INTO task_history(task_id, actor_id, action, before_state, after_state, note)
        SELECT id,:u,:action,CAST(:before AS jsonb),to_jsonb(t) ||
            jsonb_build_object('prerequisite_ids', coalesce(
                (SELECT jsonb_agg(prerequisite_id ORDER BY prerequisite_id)
                 FROM task_dependencies WHERE task_id=t.id), '[]'::jsonb)),:note
        FROM team_tasks t WHERE id=:id"""),
        dict(u=actor_id, action=action, before=before_state, note=note, id=task_id))


def capture_task(db, task_id):
    return db.execute(text("""SELECT CAST(to_jsonb(t) ||
        jsonb_build_object('prerequisite_ids',coalesce(
            (SELECT jsonb_agg(prerequisite_id ORDER BY prerequisite_id)
             FROM task_dependencies WHERE task_id=t.id),'[]'::jsonb)) AS text)
        FROM team_tasks t WHERE id=:id"""), {"id": task_id}).scalar_one()


def validate_assignment(db, project, data, task_id=None):
    if data.deadline > project.ends_at:
        raise RecruitmentError(422, "TASK_AFTER_PROJECT_END", "任务截止时间不能晚于项目结束时间")
    if not row(db, """SELECT id FROM memberships WHERE id=:m AND project_id=:p AND left_at IS NULL""",
               m=data.assignee_membership_id, p=project.id):
        raise RecruitmentError(422, "INVALID_ASSIGNEE", "责任人须为本团队有效成员")
    if not data.prerequisite_ids:
        return
    existing = db.execute(text("""SELECT count(*) FROM team_tasks WHERE project_id=:p AND id=ANY(:ids)"""),
                          dict(p=project.id, ids=data.prerequisite_ids)).scalar_one()
    if existing != len(data.prerequisite_ids):
        raise RecruitmentError(422, "INVALID_PREREQUISITE", "前置任务须属于当前项目")
    if task_id is not None and row(db, """WITH RECURSIVE ancestors(id) AS (
        SELECT unnest(CAST(:ids AS bigint[]))
        UNION
        SELECT d.prerequisite_id FROM task_dependencies d JOIN ancestors a ON a.id=d.task_id
        WHERE d.project_id=:p
    ) SELECT id FROM ancestors WHERE id=:id""", ids=data.prerequisite_ids, p=project.id, id=task_id):
        raise RecruitmentError(409, "TASK_CYCLE", "前置任务不能形成循环")


def store_dependencies(db, project_id, task_id, prerequisite_ids):
    db.execute(text("DELETE FROM task_dependencies WHERE task_id=:id"), {"id": task_id})
    if prerequisite_ids:
        db.execute(text("""INSERT INTO task_dependencies(project_id,task_id,prerequisite_id)
            SELECT :p,:id,unnest(CAST(:ids AS bigint[]))"""),
            dict(p=project_id, id=task_id, ids=prerequisite_ids))


@router.get("/projects/{project_id}/tasks")
def list_tasks(project_id: int, user=Depends(identity), db: Session = Depends(db_session)):
    project, _ = team_access(db, project_id, user["id"])
    tasks = db.execute(text(TASK_SELECT + " WHERE t.project_id=:p ORDER BY t.id"), {"p":project_id}).mappings()
    result = {"items": [dict(task) for task in tasks]}
    if project.owner_id == user["id"] and model_key():
        result["risk_explanation_available"] = True
        if project.ends_at > datetime.now(timezone.utc):
            result["model_available"] = True
    return result


@router.post("/tasks/{task_id}/risk-explanation")
def explain_task_risk(task_id: int, user=Depends(identity), db: Session = Depends(db_session)):
    _, _, task = task_access(db, task_id, user["id"], owner=True)
    if task["status"] == "completed" or not (task["overdue"] or task["unfinished_prerequisite_ids"]):
        raise RecruitmentError(409, "TASK_RISK_CHANGED", "任务状态已更新，请查看最新看板")
    key = model_key()
    if not key:
        raise RecruitmentError(503, "TASK_MODEL_DISABLED", "AI 解读暂不可用，可继续查看进度提醒")
    snapshot = risk_snapshot(db, task)
    db.rollback()

    recommendations = choose_actions(key, user["id"], snapshot)
    _, _, current = task_access(db, task_id, user["id"], owner=True)
    if risk_snapshot(db, current) != snapshot:
        raise RecruitmentError(409, "TASK_RISK_CHANGED", "任务状态已更新，请查看最新看板")
    if not recommendations:
        raise RecruitmentError(502, "TASK_RISK_MODEL_UNAVAILABLE", "暂时无法生成解读，可继续查看进度提醒")
    return {"task_id": task_id, "version": current["version"], "recommendations": recommendations}


@router.post("/projects/{project_id}/tasks/suggest")
def suggest_tasks(project_id: int, data: DraftRequest, user=Depends(identity), db: Session = Depends(db_session)):
    project, _ = team_access(db, project_id, user["id"], owner=True)
    key = model_key()
    if not key:
        raise RecruitmentError(503, "TASK_MODEL_DISABLED", "AI 草稿暂不可用，可使用批量新建")
    now = datetime.now(timezone.utc)
    if project.ends_at <= now:
        raise RecruitmentError(422, "PROJECT_ENDED", "项目已结束")
    members = db.execute(text("""SELECT m.id, m.role_id,
            coalesce(r.name, CASE WHEN m.user_id=:owner THEN '项目负责人' ELSE '团队成员' END) AS role
        FROM memberships m LEFT JOIN recruitment_roles r ON r.id=m.role_id AND r.project_id=m.project_id
        WHERE m.project_id=:p AND m.left_at IS NULL
        ORDER BY m.id LIMIT :limit"""), {"p":project_id, "owner":project.owner_id, "limit":MAX_MEMBERS}).mappings()
    by_ref = {f"M{i}": member for i, member in enumerate(members, 1)}
    db.rollback()

    suggestions = propose_tasks(key, user["id"], project, data.stage_goal, by_ref, now)
    if not suggestions:
        raise RecruitmentError(502, "TASK_MODEL_UNAVAILABLE", "暂时无法生成任务草稿，可重试或使用批量新建")
    current, _ = team_access(db, project_id, user["id"], owner=True)
    planning_fields = ("goal", "expected_output", "starts_at", "ends_at")
    if any(current[field] != project[field] for field in planning_fields):
        raise RecruitmentError(409, "PROJECT_PLAN_CHANGED", "项目计划已更新，请重新生成")
    now = datetime.now(timezone.utc)
    if current.ends_at <= now:
        raise RecruitmentError(422, "PROJECT_ENDED", "项目已结束")
    active_roles = dict(db.execute(text("""SELECT id,role_id FROM memberships
        WHERE project_id=:p AND left_at IS NULL AND id=ANY(:ids)"""),
        {"p":project_id, "ids":[member.id for member in by_ref.values()]}).tuples().all())

    items = []
    for i, task in enumerate(suggestions, 1):
        candidate = by_ref.get(task.member_ref)
        assignee = None
        if candidate and candidate.id in active_roles and active_roles[candidate.id] == candidate.role_id:
            assignee = candidate.id
        due = task.due_at
        if due and not max(now, current.starts_at) <= due <= current.ends_at:
            due = None
        items.append({"draft_id":i, "title":redact(task.title), "deliverable":redact(task.deliverable),
                      "criteria":redact(task.criteria), "assignee_membership_id":assignee, "deadline":due,
                      "draft_prerequisites":task.depends_on})
    return {"items": items}


@router.get("/tasks/{task_id}/history")
def task_history(task_id: int, user=Depends(identity), db: Session = Depends(db_session)):
    project, _, _ = task_access(db, task_id, user["id"])
    events = db.execute(text("""SELECT h.*,
        coalesce(actor_profile.display_name, actor.username) AS actor_name,
        coalesce(previous_profile.display_name, previous_user.username) AS previous_assignee_name,
        coalesce(next_profile.display_name, next_user.username) AS next_assignee_name
        FROM task_history h
        JOIN users actor ON actor.id=h.actor_id
        LEFT JOIN profiles actor_profile ON actor_profile.user_id=actor.id
        LEFT JOIN memberships previous_member ON previous_member.project_id=:project
            AND previous_member.id=CAST(h.before_state->>'assignee_membership_id' AS bigint)
        LEFT JOIN users previous_user ON previous_user.id=previous_member.user_id
        LEFT JOIN profiles previous_profile ON previous_profile.user_id=previous_member.user_id
        LEFT JOIN memberships next_member ON next_member.project_id=:project
            AND next_member.id=CAST(h.after_state->>'assignee_membership_id' AS bigint)
        LEFT JOIN users next_user ON next_user.id=next_member.user_id
        LEFT JOIN profiles next_profile ON next_profile.user_id=next_member.user_id
        WHERE h.task_id=:id ORDER BY h.id"""), {"project": project.id, "id": task_id}).mappings()
    return {"items": [dict(event) for event in events]}


def insert_task(db, project_id, data, actor_id, prerequisite_ids):
    new = row(db, """INSERT INTO team_tasks(project_id,title,deliverable,criteria,deadline,assignee_membership_id)
        VALUES(:p,:title,:deliverable,:criteria,:deadline,:assignee_membership_id) RETURNING id""",
        p=project_id, **data.model_dump(include={"title", "deliverable", "criteria", "deadline", "assignee_membership_id"}))
    store_dependencies(db, project_id, new.id, prerequisite_ids)
    record_task(db, new.id, actor_id, "created")
    return new.id


@router.post("/projects/{project_id}/tasks", status_code=201)
def create_task(project_id: int, data: TaskInput, user=Depends(identity), db: Session = Depends(db_session)):
    project, _ = team_access(db, project_id, user["id"], owner=True, write=True)
    validate_assignment(db, project, data)
    task_id = insert_task(db, project_id, data, user["id"], data.prerequisite_ids)
    result = task_view(db, task_id)
    db.commit()
    return result


@router.post("/projects/{project_id}/tasks/batch", status_code=201)
def create_batch(project_id: int, data: TaskBatch, user=Depends(identity), db: Session = Depends(db_session)):
    project, _ = team_access(db, project_id, user["id"], owner=True, write=True)
    params = {"p": project_id, "request_id": data.request_id}
    digest = sha256(data.model_dump_json().encode("utf-8")).hexdigest()
    receipt = row(db, """SELECT request_digest, task_ids FROM task_batches
        WHERE project_id=:p AND request_id=:request_id""", **params)
    if receipt:
        if receipt.request_digest != digest:
            raise RecruitmentError(409, "TASK_BATCH_ALREADY_SAVED", "这批任务已保存，请返回看板核对")
        return {"task_ids": receipt.task_ids}

    selected = {task.draft_id: task for task in data.tasks}
    if len(selected) != len(data.tasks):
        raise RecruitmentError(422, "DUPLICATE_TASK_DRAFT", "任务草稿编号不可重复")
    dependencies = {task.draft_id: task.draft_prerequisites for task in data.tasks}
    if any(set(ids) - selected.keys() or len(set(ids)) != len(ids) for ids in dependencies.values()):
        raise RecruitmentError(422, "INVALID_DRAFT_PREREQUISITE", "选中任务的前置草稿也须选中，且不可重复")
    try:
        order = tuple(TopologicalSorter(dependencies).static_order())
    except CycleError as error:
        raise RecruitmentError(409, "TASK_CYCLE", "前置任务不能形成循环") from error

    for task in data.tasks:
        if len(task.prerequisite_ids) + len(task.draft_prerequisites) > 100:
            raise RecruitmentError(422, "INVALID_PREREQUISITE", "每项任务最多可有 100 项前置任务")
        validate_assignment(db, project, task)

    created = {}
    for draft_id in order:
        task = selected[draft_id]
        prerequisites = task.prerequisite_ids + [created[other] for other in task.draft_prerequisites]
        created[draft_id] = insert_task(db, project_id, task, user["id"], prerequisites)

    result = [created[task.draft_id] for task in data.tasks]
    db.execute(text("""INSERT INTO task_batches(project_id,request_id,request_digest,task_ids)
        VALUES(:p,:request_id,:digest,:ids)"""), dict(params, digest=digest, ids=result))
    db.commit()
    return {"task_ids": result}


@router.put("/tasks/{task_id}")
def edit_task(task_id: int, data: TaskEdit, user=Depends(identity), db: Session = Depends(db_session)):
    project, _, task = task_access(db, task_id, user["id"], owner=True, write=True)
    require_version(task, data.version)
    if task["status"] in {"completed", "awaiting_review"}:
        raise RecruitmentError(409, "TASK_STATE", "只能修改待办或进行中的任务")
    validate_assignment(db, project, data, task_id)
    before = capture_task(db, task_id)
    reassigned = task["assignee_membership_id"] != data.assignee_membership_id
    db.execute(text("""UPDATE team_tasks SET title=:title,deliverable=:deliverable,criteria=:criteria,
        deadline=:deadline,assignee_membership_id=:assignee_membership_id,
        status=CASE WHEN :reassign THEN 'todo' ELSE status END,
        output_url=CASE WHEN :reassign THEN NULL ELSE output_url END,
        version=version+1,updated_at=clock_timestamp() WHERE id=:id"""),
        dict(data.model_dump(exclude={"prerequisite_ids", "version"}), id=task_id, reassign=reassigned))
    store_dependencies(db, project.id, task_id, data.prerequisite_ids)
    record_task(db, task_id, user["id"], "reassigned" if reassigned else "edited", before)
    result = task_view(db, task_id)
    db.commit()
    return result


def transition(db, task, user_id, action, status, output_url=None, note=None):
    task_id = task["id"]
    before = capture_task(db, task_id)
    db.execute(text("""UPDATE team_tasks SET status=:status,output_url=coalesce(:output,output_url),
        version=version+1,updated_at=clock_timestamp() WHERE id=:id"""),
        dict(status=status, output=output_url, id=task_id))
    record_task(db, task_id, user_id, action, before, note)
    result = task_view(db, task_id)
    db.commit()
    return result


def require_assignee(member, task):
    if task["assignee_membership_id"] != member.id:
        raise RecruitmentError(403, "ASSIGNEE_REQUIRED", "此操作仅当前任务责任人可执行")


@router.post("/tasks/{task_id}/start")
def start(task_id: int, data: Versioned, user=Depends(identity), db: Session = Depends(db_session)):
    _, member, task = task_access(db, task_id, user["id"], write=True)
    require_assignee(member, task)
    require_version(task, data.version)
    if task["status"] != "todo":
        raise RecruitmentError(409, "TASK_STATE", "只能开始待办任务")
    return transition(db, task, user["id"], "started", "in_progress")


@router.post("/tasks/{task_id}/submit")
def submit(task_id: int, data: Submission, user=Depends(identity), db: Session = Depends(db_session)):
    _, member, task = task_access(db, task_id, user["id"], write=True)
    require_assignee(member, task)
    require_version(task, data.version)
    if task["status"] == "awaiting_review":
        if task["overdue"]:
            raise RecruitmentError(409, "TASK_DEADLINE_PASSED", "任务已截止，无法更正待验收链接，请联系负责人")
        if task["output_url"] == str(data.output_url):
            return task
    elif task["status"] != "in_progress":
        raise RecruitmentError(409, "TASK_STATE", "只能提交进行中的任务或更正待验收的成果")
    return transition(db, task, user["id"], "submitted", "awaiting_review", str(data.output_url))


@router.post("/tasks/{task_id}/review")
def review(task_id: int, data: Review, user=Depends(identity), db: Session = Depends(db_session)):
    _, _, task = task_access(db, task_id, user["id"], owner=True, write=True)
    require_version(task, data.version)
    if task["status"] != "awaiting_review":
        raise RecruitmentError(409, "TASK_STATE", "只能验收已提交的任务")
    approved = data.decision == "approve"
    return transition(db, task, user["id"], "approved" if approved else "returned",
                      "completed" if approved else "in_progress", note=data.note)
