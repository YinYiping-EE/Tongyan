"""Prepare and summarize the search and draft-editing measurements for a Tongyan trial."""
import argparse
from datetime import datetime
import json
from pathlib import Path
from statistics import median
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from evaluate_ai import write_json


ATTEMPTS = (
    ("2", "web", "rules"), ("2", "ai", "assisted"),
    ("3", "ai", "assisted"), ("3", "web", "rules"),
    ("4", "web", "assisted"), ("4", "ai", "rules"),
    ("5", "ai", "rules"), ("5", "web", "assisted"),
)
MAX_HOURS = 4
FIELD_GROUPS = {
    "recruitment": ("title", "summary", "goal", "expected_output", "starts_at", "ends_at", "deadline",
                    "roles.1.name", "roles.1.capacity", "roles.1.min_hours", "roles.1.accepts_beginners",
                    "roles.1.prerequisites", "roles.1.responsibilities", "roles.1.required_skills"),
    "tasks": ("tasks.1.title", "tasks.1.deliverable", "tasks.1.criteria", "tasks.1.deadline",
              "tasks.1.assignee_membership_id", "tasks.1.prerequisite_ids"),
}


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Candidate(Record):
    project_id: int = Field(gt=0)
    role_id: int = Field(gt=0)
    direction: Literal["web", "ai", "hardware"]
    accepts_beginners: bool
    min_hours: float = Field(ge=0.5, le=40)
    remaining_capacity: int = Field(ge=0)
    recruitment_status: Literal["published", "paused", "closed", "ended", "full"]
    deadline: AwareDatetime
    already_applied_or_joined: bool


class Search(Record):
    participant: Literal["2", "3", "4", "5"]
    topic: Literal["web", "ai"]
    mode: Literal["rules", "assisted"]
    started_at: AwareDatetime
    ended_at: AwareDatetime
    outcome: Literal["found", "not_found", "stopped"]
    ai_ranking: Literal["shown", "fallback", "not_reached"] | None
    candidate: Candidate | None
    observation: str = ""


FieldValue = str | bool | int | float | list[str | int] | None


class Draft(Record):
    kind: Literal["recruitment", "tasks"]
    outcome: Literal["saved", "abandoned"]
    before: dict[str, FieldValue]
    after: dict[str, FieldValue]
    observation: str = ""


class Trial(Record):
    commit: str = Field(pattern=r"^[a-f0-9]{7,40}$")
    data: Literal["observed", "synthetic"]
    searches: list[Search]
    drafts: list[Draft]


def template(commit, data, output):
    if not 7 <= len(commit) <= 40 or any(char not in "abcdef0123456789" for char in commit):
        raise ValueError("Use the tested Git commit's 7–40 character lowercase hexadecimal ID.")
    searches = [
        {"participant": participant, "topic": topic, "mode": mode, "started_at": None, "ended_at": None,
         "outcome": None, "ai_ranking": None, "candidate": None, "observation": ""}
        for participant, topic, mode in ATTEMPTS
    ]
    drafts = [
        {"kind": kind, "outcome": None, "before": dict.fromkeys(fields), "after": dict.fromkeys(fields),
         "observation": ""}
        for kind, fields in FIELD_GROUPS.items()
    ]
    write_json(output, {"commit": commit, "data": data, "searches": searches, "drafts": drafts})


def match_candidate(candidate: Candidate, topic: str, ended_at: datetime):
    return (candidate.direction == topic and candidate.accepts_beginners and candidate.min_hours <= MAX_HOURS
            and candidate.remaining_capacity > 0 and candidate.recruitment_status == "published"
            and candidate.deadline > ended_at and not candidate.already_applied_or_joined)


def search_records(searches):
    records = []
    seen = set()
    for entry in searches:
        key = (entry.participant, entry.topic, entry.mode)
        if key not in ATTEMPTS or key in seen:
            raise ValueError(f"Unexpected or duplicate search attempt: {key}.")
        seen.add(key)
        elapsed = (entry.ended_at - entry.started_at).total_seconds()
        if elapsed < 0:
            raise ValueError(f"Search ended before it started: {key}.")
        if (entry.outcome == "found") != (entry.candidate is not None):
            raise ValueError(f"Record a candidate exactly when the participant selected one: {key}.")
        if (entry.mode == "assisted") != (entry.ai_ranking is not None):
            raise ValueError(f"Record the AI ranking state for the assisted attempt only: {key}.")
        if entry.candidate and not match_candidate(entry.candidate, entry.topic, entry.ended_at):
            raise ValueError(f"The selected role did not meet the trial criteria: {key}.")
        records.append({"participant": entry.participant, "topic": entry.topic, "mode": entry.mode,
                        "outcome": entry.outcome, "elapsed_seconds": elapsed, "ai_ranking": entry.ai_ranking,
                        "project_id": entry.candidate.project_id if entry.candidate else None,
                        "role_id": entry.candidate.role_id if entry.candidate else None,
                        "observation": entry.observation})
    missing = [{"participant": p, "topic": t, "mode": m} for p, t, m in ATTEMPTS if (p, t, m) not in seen]
    return records, missing


def summarize_searches(records):
    summary = {}
    for topic in ("web", "ai"):
        modes = {}
        for mode in ("rules", "assisted"):
            assigned = [record for record in records if record["topic"] == topic and record["mode"] == mode]
            times = [record["elapsed_seconds"] for record in assigned if record["outcome"] == "found"]
            modes[mode] = {"attempts": len(assigned), "found": len(times),
                           "not_found": sum(record["outcome"] == "not_found" for record in assigned),
                           "stopped": sum(record["outcome"] == "stopped" for record in assigned),
                           "median_found_seconds": median(times) if times else None}
            if mode == "assisted":
                modes[mode]["ai_ranking"] = {
                    state: sum(record["ai_ranking"] == state for record in assigned)
                    for state in ("shown", "fallback", "not_reached")
                }
        summary[topic] = modes
    return summary


def field_value(value):
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, list):
        return [field_value(item) for item in value] or None
    return value


def changed_drafts(drafts):
    result = []
    for entry in drafts:
        before = {key: field_value(value) for key, value in entry.before.items()}
        after = {key: field_value(value) for key, value in entry.after.items()}
        changed = sorted(key for key in before.keys() | after.keys() if before.get(key) != after.get(key))
        if entry.outcome == "saved" and not any(value is not None for value in after.values()):
            raise ValueError(f"Include the saved draft field values for {entry.kind}.")
        result.append({"kind": entry.kind, "outcome": entry.outcome,
                       "changed_fields": changed if entry.outcome == "saved" else None,
                       "changed_field_count": len(changed) if entry.outcome == "saved" else None,
                       "observation": entry.observation})
    return result


def score(input_path, output):
    trial = Trial.model_validate_json(input_path.read_bytes())
    searches, missing = search_records(trial.searches)
    drafts = changed_drafts(trial.drafts)
    write_json(output, {"commit": trial.commit, "data": trial.data, "search_summary": summarize_searches(searches),
                        "searches": searches, "missing_searches": missing, "draft_edits": drafts,
                        "missing_drafts": sorted(FIELD_GROUPS.keys() - {item["kind"] for item in drafts})})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("template")
    create.add_argument("--commit", required=True, help="Git commit running in the trial")
    create.add_argument("--data", choices=("observed", "synthetic"), required=True)
    create.add_argument("--output", required=True, type=Path)
    summarize = commands.add_parser("score")
    summarize.add_argument("--input", required=True, type=Path)
    summarize.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "template":
            template(args.commit, args.data, args.output)
        else:
            score(args.input, args.output)
    except ValidationError as error:
        locations = [f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in error.errors()]
        parser.exit(1, "Trial records are incomplete or invalid.\n" + "\n".join(locations) + "\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"Trial recording failed: {error}\n")


if __name__ == "__main__":
    main()
