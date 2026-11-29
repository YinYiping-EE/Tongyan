"""Run the NFR07 scenarios and save traceable local verification results."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from xml.etree import ElementTree

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError

from ai_reliability_cases import CASES
from package_api import git_source
from verify_release import BACKEND, database_url, require_empty_database


def scenario_rows():
    if len(CASES) != 5 or any(len(cases) != 10 for _, cases in CASES.values()):
        raise ValueError("NFR07 requires five groups of ten scenarios.")
    return [
        {"id": f"{prefix}-{index:02d}", "feature": feature, "scenario": scenario, "test": node}
        for prefix, (feature, cases) in CASES.items()
        for index, (scenario, node) in enumerate(cases, 1)
    ]


def test_status(xml_path):
    if not xml_path.is_file():
        return {}
    statuses = {}
    for case in ElementTree.parse(xml_path).iter("testcase"):
        path = case.get("classname", "").replace(".", "/")
        node = f"{path}.py::{case.get('name')}"
        if case.find("failure") is not None or case.find("error") is not None:
            statuses[node] = "failed"
        elif case.find("skipped") is not None:
            statuses[node] = "skipped"
        else:
            statuses[node] = "passed"
    return statuses


def verify(output):
    rows = scenario_rows()
    nodes = sorted({row["test"] for row in rows})
    source = git_source()
    address = database_url()
    environment = dict(os.environ, APP_ORIGIN="http://testserver", JWT_SECRET=secrets.token_urlsafe(42),
                       TONGYAN_TEST_DB="1")
    for key in ("DASHSCOPE_API_KEY", "TONGYAN_TEST_LIVE_HTTP", "PYTEST_ADDOPTS"):
        environment.pop(key, None)
    engine = create_engine(address, connect_args={"connect_timeout": 5})
    xml_path = output / "test-results.xml"
    try:
        with engine.connect() as connection:
            require_empty_database(connection, address.database)
            output.mkdir(parents=True, exist_ok=False)
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND,
                           env=environment, check=True)
            tests = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                                    f"--junitxml={xml_path}", *nodes], cwd=BACKEND, env=environment)
    finally:
        engine.dispose()

    statuses = test_status(xml_path)
    for row in rows:
        row["status"] = statuses.get(row["test"], "not_run")
    counts = Counter(row["status"] for row in rows)
    report = {
        "requirement": "NFR07",
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "source_unchanged": git_source() == source,
        "schema": ScriptDirectory.from_config(Config(
            str(BACKEND / "alembic.ini"), config_args={"here": str(BACKEND)},
        )).get_current_head(),
        "provider": "simulated",
        "test_nodes": len(nodes),
        "pytest_exit_code": tests.returncode,
        "summary": dict(counts),
        "scenarios": rows,
    }
    (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"NFR07: {counts['passed']}/{len(rows)} scenarios passed ({len(nodes)} pytest nodes). Report: {output}")
    return tests.returncode == 0 and counts["passed"] == len(rows) and report["source_unchanged"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New directory for the JSON report and pytest XML")
    try:
        if not verify(parser.parse_args().output.resolve()):
            parser.exit(1, "One or more NFR07 scenarios were not verified. See report.json.\n")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, SQLAlchemyError, ElementTree.ParseError) as error:
        parser.exit(1, f"Reliability verification failed: {error}\n")


if __name__ == "__main__":
    main()
