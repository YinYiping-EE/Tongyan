"""Collect reproducible Tongyan AI comparisons and combine independent reviews."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from math import ceil
import os
from pathlib import Path
import secrets
import subprocess
import sys
from time import perf_counter_ns
from unittest.mock import patch
from uuid import uuid4

from ai_evaluation_cases import DATASET_VERSION, TOPICS, knowledge_cases, recommendation_cases


ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "http://testserver"
PREFIX = "/tongyan/api/v1"
SOURCE = "同研 AI 评测自编合成资料"
REVIEW_COLUMNS = ("评审人", "认可", "题号", "题目", "查询条件", "参考出处", "参考事实", "待评结果", "条目编号")
DIRECTIONS = {"ai": "人工智能", "web": "软件与 Web", "hardware": "嵌入式与硬件"}


def write_json(path, data):
    with path.open("x", encoding="utf-8") as output:
        json.dump(data, output, indent=2, ensure_ascii=False, allow_nan=False)
        output.write("\n")


def write_review_csv(path, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(REVIEW_COLUMNS)
        for row in rows:
            item = row["item"]
            query = row["input"]
            if row["task"] == "recommendation":
                skills = "、".join(query["skills"]) or "不限"
                directions = "、".join(DIRECTIONS[value] for value in query["directions"])
                time = query["weekly_hours"]
                requirement = "须接收新手" if query["beginners"] else "不限新手条件"
                beginner_policy = "接收新手" if item["accepts_beginners"] else "要求相关基础"
                filters = f"{directions}，已有技能 {skills}，每周可投入 {time} 小时，{requirement}"
                result = (f"{item['title']} · {item['role_name']} · {DIRECTIONS[item['direction']]}。"
                          f"每周最低 {item['min_hours']} 小时，剩余 {item['remaining_capacity']} 个名额，{beginner_policy}。"
                          f"所需基础为{item['prerequisites']}。"
                          f"岗位职责为{item['responsibilities']}。")
            else:
                filters = ""
                result = f"{item['title']} · v{item['revision']} · {item['source']}\n{item['excerpt']}"
            writer.writerow([
                "", "", row["case"], row["goal"], filters, row.get("reference_title"),
                row.get("reference_fact"), result, row["review_id"],
            ])


def post(client, path, body=None):
    response = client.post(PREFIX + path, json=body)
    response.raise_for_status()
    return response.json()


def synthetic_account(stack, app, engine, username, admin=False):
    from fastapi.testclient import TestClient
    from sqlalchemy import text

    invite = secrets.token_urlsafe(24)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO signup_codes(digest) VALUES (:digest)"),
                     {"digest": sha256(invite.encode()).hexdigest()})
    client = stack.enter_context(TestClient(app, base_url=ORIGIN, headers={"origin": ORIGIN},
                                          raise_server_exceptions=False))
    credentials = {"username": username, "password": secrets.token_hex(20) + "a1"}
    identity = post(client, "/auth/register", dict(credentials, invite_code=invite))
    if admin:
        with engine.begin() as conn:
            conn.execute(text("UPDATE users SET is_admin=true WHERE id=:id"), {"id": identity["id"]})
    client.headers["x-csrf-token"] = post(client, "/auth/login", credentials)["csrf"]
    return client


def seed_projects_and_articles(owner, admin, now):
    projects, articles = {}, {}
    for key, title, direction, skills, hours, role, goal, article_title, facts in TOPICS:
        project = post(owner, "/projects", {
            "title": title, "category": "课程项目", "direction": direction, "summary": goal,
            "goal": goal, "expected_output": "提交一份带过程记录的成果",
            "starts_at": (now + timedelta(days=10)).isoformat(),
            "ends_at": (now + timedelta(days=40)).isoformat(),
            "deadline": (now + timedelta(days=9)).isoformat(),
            "roles": [{"name": role, "capacity": 2, "min_hours": hours, "accepts_beginners": True,
                       "prerequisites": "了解" + "、".join(skills), "responsibilities": goal,
                       "required_skills": skills}],
        })
        post(owner, f"/projects/{project['id']}/publish")
        projects[key] = project["id"]
        body = "".join(fact for _, fact in facts) + (
            "这些说明适用于本评测中的实践记录。开始前由小组成员共同核对记录口径，"
            "完成后核对记录是否完整，保存原始资料与整理结果。遇到无法复现的情况，把当前操作过程记在复核表上。"
        )
        version = post(owner, "/articles", {
            "title": article_title, "direction": direction, "stage": "入门",
            "body": body, "source": SOURCE, "authorization": "同研评测自编内容，允许用于项目测试",
        })
        path = f"/article-versions/{version['id']}"
        post(owner, path + "/submit")
        post(admin, path + "/review", {"decision": "publish", "note": "核对合成评测事实"})
        articles[key] = {"id": version["article_id"], "revision": 1}
    return projects, articles


def collect_case(client, case, mode, projects, articles, provider):
    recommendation = case["task"] == "recommendation"
    path = ("/recommendations/semantic" if mode == "model" else "/recommendations/rules") if recommendation else (
        "/knowledge/answer" if mode == "model" else "/knowledge/search"
    )
    calls_before = provider.call_count
    start = perf_counter_ns()
    response = client.post(PREFIX + path, json=case["input"])
    elapsed = round((perf_counter_ns() - start) / 1_000_000, 3)
    payload = response.json() if "application/json" in response.headers.get("content-type", "") else {}
    items = payload.get("items", []) if response.is_success else []
    if recommendation:
        items = items[:3]
        display_fields = ("project_id", "role_id", "title", "role_name", "direction", "min_hours", "accepts_beginners",
                          "remaining_capacity", "deadline", "prerequisites", "responsibilities",
                          "matched_skills", "missing_skills")
        target = projects[case["topic"]]
        fixture_match = any(item["project_id"] == target for item in items)
    else:
        display_fields = ("id", "title", "source", "revision", "updated_at", "excerpt")
        target = articles[case["topic"]]
        fixture_match = any(item["id"] == target["id"] and item["revision"] == target["revision"]
                            and case["reference_fact"] in item["excerpt"] for item in items)
    return {"case": case["id"], "task": case["task"], "mode": mode, "status": response.status_code,
            "method": payload.get("method", payload.get("kind")),
            "provider_calls": provider.call_count - calls_before, "elapsed_ms": elapsed,
            "fixture_match": fixture_match, "expected_empty": case.get("expected_empty", False),
            "error_code": (payload.get("code") or f"HTTP_{response.status_code}") if not response.is_success else None,
            "items": [
                {"review_id": uuid4().hex, "display": {field: item[field] for field in display_fields},
                 **({"semantic_scored": item.get("semantic_similarity") is not None} if recommendation else {})}
                for item in items
            ]}


def model_execution(row):
    if row["status"] >= 400:
        return "request_error"
    if not row["items"]:
        return "expected_empty" if row["expected_empty"] else "no_results"
    if row["task"] == "knowledge":
        return "cited_answer"
    if any(item.get("semantic_scored") for item in row["items"]):
        return "semantic_ranking"
    if all("semantic_scored" in item for item in row["items"]):
        return "rules_fallback"
    # Reports collected before per-item scoring metadata can still identify the returned method.
    method = row.get("method") or ""
    if method.startswith(("pgvector-", "embedding-")):
        return "semantic_ranking"
    if method.startswith("tags-"):
        return "rules_fallback"
    return "unclassified"


def summarize(records):
    result = {}
    groups = {(row["mode"], row["task"]) for row in records}
    for mode, task in sorted(groups):
        rows = [row for row in records if (row["mode"], row["task"]) == (mode, task)]
        durations = sorted(row["elapsed_ms"] for row in rows)
        metrics = {
            "queries": len(rows), "errors": sum(row["status"] >= 400 for row in rows),
            "no_results": sum(row["status"] < 400 and not row["items"] for row in rows),
            "fixture_matches": sum(row["fixture_match"] for row in rows),
            "positive_fixture_cases": sum(not row["expected_empty"] for row in rows),
            "expected_empty_passed": sum(row["expected_empty"] and row["status"] < 400 and not row["items"] for row in rows),
            "provider_calls": sum(row["provider_calls"] for row in rows),
            "p50_ms": durations[ceil(len(rows) * .50) - 1],
            "p95_ms": durations[ceil(len(rows) * .95) - 1],
        }
        if mode == "model":
            metrics["execution_counts"] = dict(sorted(Counter(model_execution(row) for row in rows).items()))
        result.setdefault(mode, {})[task] = metrics
    return result


def collect(output, real_model, *, simulated_provider=False):
    from contextlib import ExitStack

    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    from verify_release import database_url, require_empty_database

    if real_model and not os.environ.get("DASHSCOPE_API_KEY", "").strip():
        raise ValueError("--model requires DASHSCOPE_API_KEY in the environment.")
    if not real_model:
        os.environ.pop("DASHSCOPE_API_KEY", None)
    address = database_url()
    now = datetime.now(timezone.utc).replace(microsecond=0)
    cases = list(recommendation_cases()) + list(knowledge_cases())
    git_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip())
    os.environ.update(APP_ORIGIN=ORIGIN, JWT_SECRET=secrets.token_urlsafe(48), TONGYAN_REUSABLE_INVITE_SHA256="")
    sys.path.insert(0, str(ROOT / "backend"))
    output.mkdir(parents=True, exist_ok=False)
    lock_engine = create_engine(address, connect_args={"connect_timeout": 5})
    try:
        with lock_engine.connect() as lock, ExitStack() as stack:
            require_empty_database(lock, address.database)
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT / "backend", check=True)
            from app import article_index, model_gateway, recruitment_index
            from app.db import engine
            from app.embeddings import BATCH_SIZE, EMBEDDING_MODEL
            from app.main import EXPECTED_REVISION, app

            stack.callback(engine.dispose)
            owner = synthetic_account(stack, app, engine, "eval_owner")
            admin = synthetic_account(stack, app, engine, "eval_admin", admin=True)
            students = {topic[0]: synthetic_account(stack, app, engine, f"eval_{topic[0]}_student")
                        for topic in TOPICS}
            projects, articles = seed_projects_and_articles(owner, admin, now)
            with patch.object(model_gateway, "HTTPSConnection", wraps=model_gateway.HTTPSConnection) as provider:
                indexed_articles = indexed_roles = 0
                if real_model:
                    with Session(engine) as db:
                        db.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
                        db.commit()
                        indexed_articles = article_index.build_index(db, model_gateway.model_key(), len(articles))
                        indexed_roles = recruitment_index.build_role_index(
                            db, model_gateway.model_key(), ceil(len(projects) / BATCH_SIZE),
                        )
                index_calls = provider.call_count
                records = [collect_case(students[case["topic"]], case, mode, projects, articles, provider)
                           for mode in (("baseline", "model") if real_model else ("baseline",)) for case in cases]
    finally:
        lock_engine.dispose()

    summary = summarize(records)
    write_json(output / "run.json", {
        "dataset": DATASET_VERSION, "as_of": now.isoformat(), "commit": git_commit, "dirty": dirty,
        "schema": EXPECTED_REVISION, "transport": "in_process_http",
        "model": {"enabled": real_model,
                  "provider": ("simulated" if simulated_provider else "dashscope") if real_model else None,
                  "embeddings": EMBEDDING_MODEL if real_model else None,
                  "chat": model_gateway.CHAT_MODEL if real_model else None,
                  "indexed_articles": indexed_articles, "indexed_roles": indexed_roles, "index_provider_calls": index_calls},
        "cases": cases, "results": records, "summary": summary,
    })
    case_by_id = {case["id"]: case for case in cases}
    rows = []
    for row in records:
        case = case_by_id[row["case"]]
        for item in row["items"]:
            rows.append({"review_id": item["review_id"], "case": case["id"], "task": case["task"],
                         "goal": case["goal"], "input": case["input"], "reference_fact": case.get("reference_fact"),
                         "reference_title": case.get("reference_title"), "item": item["display"], "accepted": None})
    rows.sort(key=lambda item: (item["case"], item["review_id"]))
    write_json(output / "review-template.json", {"reviewer": "", "items": rows})
    write_review_csv(output / "review-template.csv", rows)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def read_review_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if not {"评审人", "认可", "条目编号"}.issubset(reader.fieldnames or []):
            raise ValueError(f"{path.name} is missing required review columns.")
        names, items = set(), []
        decisions = {"是": True, "否": False, "true": True, "false": False}
        for row in reader:
            if None in row:
                raise ValueError(f"{path.name} contains a row with extra columns.")
            name = (row["评审人"] or "").strip()
            if name:
                names.add(name)
            items.append({
                "review_id": (row["条目编号"] or "").strip(),
                "accepted": decisions.get((row["认可"] or "").strip().casefold()),
            })
        return {"reviewer": next(iter(names)) if len(names) == 1 else "", "items": items}


def read_review(path, expected_ids):
    data = read_review_csv(path) if path.suffix.lower() == ".csv" else json.loads(path.read_text(encoding="utf-8"))
    reviewer = data.get("reviewer")
    rows = data["items"]
    accepted = {row["review_id"]: row["accepted"] for row in rows}
    if (not isinstance(reviewer, str) or not reviewer.strip()
            or len(accepted) != len(rows) or accepted.keys() != expected_ids):
        raise ValueError(f"{path.name} must identify the reviewer and cover every item exactly once.")
    if any(type(value) is not bool for value in accepted.values()):
        raise ValueError(f"{path.name} requires true or false on each item.")
    return reviewer.strip(), accepted


def agreed_relevance(rows, approved):
    items = [item for row in rows for item in row["items"]]
    count = sum(item["review_id"] in approved for item in items)
    return {"accepted": count, "total": len(items), "rate": count / len(items) if items else None}


def grade(run_path, reviews, output):
    run = json.loads(run_path.read_text(encoding="utf-8"))
    records = run["results"]
    ids = {item["review_id"] for row in records for item in row["items"]}
    (name_a, first), (name_b, second) = [read_review(path, ids) for path in reviews]
    if name_a.casefold() == name_b.casefold():
        raise ValueError("Use reviews from two different people.")
    combined = {key for key in ids if first[key] and second[key]}
    summary = summarize(records)
    for mode, tasks in summary.items():
        for task, metrics in tasks.items():
            rows = [row for row in records if (row["mode"], row["task"]) == (mode, task)]
            if task == "recommendation":
                metrics["top3_agreed_relevance"] = agreed_relevance(rows, combined)
                if mode == "model":
                    metrics["top3_agreed_by_execution"] = {
                        state: agreed_relevance([row for row in rows if model_execution(row) == state], combined)
                        for state in ("semantic_ranking", "rules_fallback", "unclassified")
                        if state in metrics["execution_counts"]
                    }
            else:
                correct = sum(any(item["review_id"] in combined for item in row["items"]) for row in rows)
                metrics["key_fact_citation"] = {"correct": correct, "queries": len(rows), "rate": correct / len(rows)}
    write_json(output, {"dataset": run["dataset"], "commit": run["commit"],
                        "model": run.get("model"),
                        "reviewers": [name_a, name_b], "summary": summary,
                        "disagreements": sorted(key for key in ids if first[key] != second[key])})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser("collect")
    capture.add_argument("--output", required=True, type=Path)
    capture.add_argument("--model", action="store_true", help="Also call the configured DashScope models.")
    review = commands.add_parser("grade")
    review.add_argument("--run", required=True, type=Path)
    review.add_argument("--review", nargs=2, required=True, type=Path)
    review.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "collect":
            collect(args.output, args.model)
        else:
            grade(args.run, args.review, args.output)
    except (csv.Error, KeyError, ValueError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Evaluation failed: {error}\n")


if __name__ == "__main__":
    main()
