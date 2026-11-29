"""Choose follow-up actions from verified task risks."""
from typing import Literal

from pydantic import Field, ValidationError
from sqlalchemy import text

from .model_gateway import structured_chat
from .projects import Form


PROMPT = (
    "Prioritize one or two follow-up actions for a campus team. The first task may be overdue; "
    "other records are its unfinished prerequisites. For each selected reference choose exactly one "
    "action from its actions list. Prefer clearing a prerequisite if it can unblock the main task. "
    "A task awaiting_review already has a submission. Return only JSON "
    '{"recommendations":[{"ref":"T0","action":"confirm_progress"}]}. Do not supply free text.'
)

Action = Literal["review_submission", "assign_owner", "confirm_progress", "split_deliverable",
                 "review_prerequisite", "advance_prerequisite"]


class ActionChoice(Form):
    ref: str = Field(pattern=r"^T[0-8]$")
    action: Action


class RiskRecommendations(Form):
    recommendations: list[ActionChoice] = Field(min_length=1, max_length=2)


def risk_snapshot(db, task):
    prerequisites = db.execute(text("""SELECT id, version, status, deadline, assignee_membership_id
        FROM team_tasks WHERE project_id=:project AND id=ANY(:ids)
        ORDER BY deadline, id LIMIT 8"""),
        {"project": task["project_id"], "ids": task["unfinished_prerequisite_ids"]}).mappings()
    return {
        "task_id": task["id"], "version": task["version"], "status": task["status"],
        "deadline": task["deadline"], "assignee_membership_id": task["assignee_membership_id"],
        "overdue": task["overdue"], "unfinished_ids": task["unfinished_prerequisite_ids"],
        "prerequisites": [dict(prerequisite) for prerequisite in prerequisites],
    }


def choose_actions(key, user_id, risk):
    options = {}
    if risk["overdue"]:
        if risk["status"] == "awaiting_review":
            actions = ["review_submission"]
        elif risk["assignee_membership_id"] is None:
            actions = ["assign_owner"]
        else:
            actions = ["confirm_progress", "split_deliverable"]
        options["T0"] = (risk["task_id"], risk["status"], risk["deadline"], actions)
    for index, prerequisite in enumerate(risk["prerequisites"], 1):
        actions = ["review_prerequisite"] if prerequisite["status"] == "awaiting_review" else ["advance_prerequisite"]
        options[f"T{index}"] = (prerequisite["id"], prerequisite["status"], prerequisite["deadline"], actions)

    context = {
        "task_status": risk["status"],
        "overdue": risk["overdue"],
        "unfinished_count": len(risk["unfinished_ids"]),
        "options": {ref: {"status": status, "deadline": deadline.isoformat(), "actions": actions}
                    for ref, (_, status, deadline, actions) in options.items()},
    }
    result = structured_chat(key, user_id, PROMPT, context, max_tokens=400)
    try:
        selected = RiskRecommendations.model_validate(result).recommendations
    except ValidationError:
        return []
    if len({item.ref for item in selected}) != len(selected):
        return []
    recommendations = []
    for item in selected:
        option = options.get(item.ref)
        if option is None or item.action not in option[3]:
            return []
        recommendations.append({"task_id": option[0], "action": item.action})
    return recommendations
