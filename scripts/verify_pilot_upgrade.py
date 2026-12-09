"""Rehearse an upgrade and restoration with synthetic data on two empty databases."""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4
from zipfile import ZipFile

from sqlalchemy import URL, create_engine
from sqlalchemy.exc import SQLAlchemyError

from check_restore import snapshot
from verify_release import ROOT, release_source, require_empty_database

sys.path.insert(0, str(ROOT / "deploy"))
from backup import backup
from restore_backup import restore


SOURCE_NAME = re.compile(r"tongyan_validation_upgrade_[a-z0-9_]{1,30}")
RECOVERY_NAME = re.compile(r"tongyan_restore_upgrade_[a-z0-9_]{1,30}")


def seed_fixture():
    from test_content_moderation import administrator, article_input
    from test_team_workspace import join, task_input
    from test_w2 import account
    from test_w3 import project, request

    owner, credentials = account(return_credentials=True)
    student = account()
    admin = administrator()
    project_id, role_id = project(owner)
    member_id = join(owner, student, project_id, role_id)
    board = f"/projects/{project_id}/tasks"
    completed = request(owner, "POST", board, 201, json=task_input(member_id))
    dependent = request(owner, "POST", board, 201, json=task_input(member_id, prerequisite_ids=[completed["id"]]))
    task = f"/tasks/{completed['id']}"
    request(student, "POST", task + "/start", json={"version": 1})
    request(student, "POST", task + "/submit", json={"version": 2, "output_url": "https://example.invalid/fixture"})
    request(owner, "POST", task + "/review", json={"version": 3, "decision": "approve", "note": "升级演练验收"})
    article = request(owner, "POST", "/articles", 201, json=article_input("升级演练入门记录"))
    version = f"/article-versions/{article['id']}"
    request(owner, "POST", version + "/submit")
    request(admin, "POST", version + "/review", json={"decision": "publish", "note": "升级演练授权已核对"})
    return {"credentials": credentials, "cookie": owner.cookies.get("tongyan_session"), "project": project_id,
            "member": member_id, "completed": completed["id"], "dependent": dependent["id"],
            "article": article["article_id"]}


def verify_fixture(mode, fixture):
    from fastapi.testclient import TestClient

    from test_team_workspace import task_input
    from test_w2 import ORIGIN, app
    from test_w3 import request

    base = f"/projects/{fixture['project']}"
    completed, dependent = fixture["completed"], fixture["dependent"]
    with TestClient(app, base_url=ORIGIN, headers={"origin": ORIGIN}) as client:
        ready = request(client, "GET", "/health")
        assert ready["ready"] is True
        headers = {"cookie": f"tongyan_session={fixture['cookie']}"}
        request(client, "GET", "/auth/me", 401 if mode == "recovered" else 200, headers=headers)
        signed_in = request(client, "POST", "/auth/login", json=fixture["credentials"])
        client.headers["x-csrf-token"] = signed_in["csrf"]
        assert fixture["member"] in {member["id"] for member in request(client, "GET", base + "/team")["members"]}
        board = base + "/tasks"
        saved = {task["id"]: task for task in request(client, "GET", board)["items"]}
        assert set(saved) == {completed, dependent} and saved[completed]["status"] == "completed"
        assert saved[dependent]["prerequisite_ids"] == [completed]
        history = request(client, "GET", f"/tasks/{completed}/history")["items"]
        assert [event["action"] for event in history] == ["created", "started", "submitted", "approved"]
        assert request(client, "GET", f"/articles/{fixture['article']}")["revision"] == 1
        if mode == "upgraded":
            first = task_input(fixture["member"], draft_id=1, prerequisite_ids=[dependent])
            second = task_input(fixture["member"], draft_id=2, draft_prerequisites=[1])
            payload = {"request_id": str(uuid4()), "tasks": [first, second]}
            result = request(client, "POST", board + "/batch", 201, json=payload)
            assert request(client, "POST", board + "/batch", 201, json=payload) == result
            tasks = {item["id"]: item for item in request(client, "GET", board)["items"]}
            first_id, second_id = result["task_ids"]
            assert tasks[first_id]["prerequisite_ids"] == [dependent]
            assert tasks[second_id]["prerequisite_ids"] == [first_id] and len(tasks) == 4
    return {"ready_schema": ready["schema"], "pre_upgrade_session": "rejected" if mode == "recovered" else "valid",
            "existing_records_checked": True, "batch_retry_checked": mode == "upgraded"}


def fixture_worker(mode, checkout):
    from sqlalchemy import make_url

    address = make_url(os.environ.get("DATABASE_URL", ""))
    pattern = RECOVERY_NAME if mode == "recovered" else SOURCE_NAME
    if not pattern.fullmatch(address.database or ""):
        raise ValueError("The fixture worker requires an isolated upgrade database.")
    sys.path[:0] = [str(checkout / name) for name in ("backend", "backend/tests")]
    from test_w2 import engine

    try:
        if mode == "seed":
            result = seed_fixture()
        else:
            result = verify_fixture(mode, json.loads(sys.stdin.read()))
        print(json.dumps(result))
    finally:
        engine.dispose()


def run_worker(mode, checkout, environment, fixture=None):
    run = subprocess.run([sys.executable, __file__, "--worker", mode, str(checkout)], env=environment,
                         input=json.dumps(fixture) if fixture else None, check=True,
                         capture_output=True, text=True, encoding="utf-8")
    return json.loads(run.stdout)


def schema_environment(database):
    # Both SQLAlchemy and pg_dump/psql use the same libpq connection settings.
    address = URL.create("postgresql+psycopg", database=database)
    environment = dict(os.environ, PGDATABASE=database, DATABASE_URL=address.render_as_string(),
                       APP_ORIGIN="http://testserver", TONGYAN_TEST_DB="1")
    for key in ("DASHSCOPE_API_KEY", "TONGYAN_TEST_LIVE_HTTP", "TONGYAN_REUSABLE_INVITE_SHA256"):
        environment.pop(key, None)
    return address, environment


def verify_upgrade(source, recovery, previous, output):
    if not SOURCE_NAME.fullmatch(source) or not RECOVERY_NAME.fullmatch(recovery):
        raise ValueError("Use an empty tongyan_validation_upgrade_* source and tongyan_restore_upgrade_* recovery.")
    release = release_source()
    previous_commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", previous + "^{commit}"], cwd=ROOT, text=True,
    ).strip()
    jwt_secret = secrets.token_urlsafe(42)
    source_address, source_env = schema_environment(source)
    recovery_address, recovery_env = schema_environment(recovery)
    source_env["JWT_SECRET"] = recovery_env["JWT_SECRET"] = jwt_secret

    def migrate(checkout):
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=checkout / "backend",
                       env=source_env, check=True)

    with ExitStack() as cleanup:
        for address in (source_address, recovery_address):
            engine = create_engine(address, connect_args={"connect_timeout": 5})
            cleanup.callback(engine.dispose)
            require_empty_database(cleanup.enter_context(engine.connect()), address.database)
        output.mkdir(parents=True, exist_ok=False)
        temporary = Path(cleanup.enter_context(TemporaryDirectory(prefix="tongyan-upgrade-")))
        archive = temporary / "previous-source.zip"
        previous_checkout = temporary / "previous"
        subprocess.run(["git", "archive", "--format=zip", "--output=" + str(archive), previous_commit,
                        "backend", "scripts/w1_scenario.py"], cwd=ROOT, check=True)
        with ZipFile(archive) as previous_source:
            previous_source.extractall(previous_checkout)

        migrate(previous_checkout)
        old = run_worker("seed", previous_checkout, source_env)
        prior = snapshot(source)
        before = run_worker("existing", previous_checkout, source_env, old)
        old_schema = before["ready_schema"]
        # backup() uses the current process's libpq environment.
        old_database = os.environ.get("PGDATABASE")
        os.environ["PGDATABASE"] = source
        try:
            saved = backup(temporary / "backups", 1)
        finally:
            if old_database is None:
                os.environ.pop("PGDATABASE", None)
            else:
                os.environ["PGDATABASE"] = old_database
        with saved.open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()

        start = monotonic()
        migrate(ROOT)
        upgrade_ms = round((monotonic() - start) * 1_000)
        migrated = snapshot(source)
        preserved = sorted(prior.keys() - {"alembic_version"})
        assert all(migrated.get(table) == prior[table] for table in preserved)
        assert migrated["knowledge_index_jobs"][0] == 1
        assert migrated["recruitment_index_jobs"][0] == 2
        assert migrated["task_batches"][0] == 0
        upgraded = run_worker("upgraded", ROOT, source_env, old)
        assert snapshot(source)["task_batches"][0] == 1

        wrong_schema = subprocess.run(
            [sys.executable, str(ROOT / "deploy/restore_backup.py"), str(saved), "--database", recovery,
             "--sha256", digest, "--expected-schema", upgraded["ready_schema"]],
            env=recovery_env, capture_output=True, text=True, encoding="utf-8",
        )
        if wrong_schema.returncode == 0 or "Unexpected backup schema revision" not in wrong_schema.stderr:
            raise RuntimeError("Restoration did not reject the archive with a mismatched schema.")

        recovered_schema, recovery_seconds = restore(saved, recovery, digest, old_schema)
        if snapshot(recovery) != prior:
            raise RuntimeError("The restored database differs from the pre-upgrade business snapshot.")
        recovered = run_worker("recovered", previous_checkout, recovery_env, old)
        assert recovered["ready_schema"] == recovered_schema == old_schema
        assert upgraded["ready_schema"] != old_schema

    if release_source() != release:
        raise RuntimeError("The Git checkout changed during verification.")
    report = {"commit": release["commit"], "previous_commit": previous_commit,
              "finished_at": datetime.now(timezone.utc).isoformat(), "data": "synthetic",
              "existing_business_tables_unchanged": preserved, "upgrade_ms": upgrade_ms,
              "index_backfill": {"article_versions": 1, "recruitment_roles": 2},
              "backup_sha256": digest, "restore_ms": round(recovery_seconds * 1_000),
              "mismatched_archive_rejected": True,
              "before": before, "upgraded": upgraded, "recovered": recovered}
    output_file = output / "upgrade.json"
    output_file.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Verified {old_schema} -> {upgraded['ready_schema']} and recovery of {len(preserved)} business tables.")
    print(output_file)


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--worker":
        fixture_worker(sys.argv[2], Path(sys.argv[3]))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="Empty tongyan_validation_upgrade_* database")
    parser.add_argument("--recovery", required=True, help="Empty tongyan_restore_upgrade_* database")
    parser.add_argument("--previous", required=True, help="Previous deployed Git commit")
    parser.add_argument("--output", required=True, type=Path, help="New directory for upgrade.json")
    args = parser.parse_args()
    try:
        verify_upgrade(args.source, args.recovery, args.previous, args.output.resolve())
    except subprocess.CalledProcessError as error:
        if error.stderr:
            print(error.stderr, file=sys.stderr)
        parser.exit(1, f"Upgrade rehearsal failed: {error}\n")
    except (OSError, ValueError, RuntimeError, SQLAlchemyError, AssertionError, KeyError) as error:
        parser.exit(1, f"Upgrade rehearsal failed: {error or type(error).__name__}\n")


if __name__ == "__main__":
    main()
