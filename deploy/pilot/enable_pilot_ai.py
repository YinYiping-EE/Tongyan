"""Check the pilot AI worker and start it after the 011 cutover."""
import argparse
import fcntl
from hashlib import file_digest
import json
import os
from pathlib import Path
import subprocess

from activate_release import API_ROOT, LOCK, RELEASE_ID, linked_release, manifest, ready_schema, release


INDEX_TIMER = "tongyan-pilot-knowledge.timer"
INDEX_SERVICE = "tongyan-pilot-knowledge.service"
SCHEMA = "011_recruitment_vectors"
ENVIRONMENT = "/etc/tongyan-pilot/api.env"
MAINTENANCE = API_ROOT / ".maintenance"
INSPECT = """
import json
import os
from pathlib import Path
import sys

from sqlalchemy import text
from app.db import engine
from app.model_gateway import model_key

revision, pid = sys.argv[1:]
running = Path(f"/proc/{pid}/environ").read_bytes().split(bytes(1))
configured = all(
    name in os.environ and os.fsencode(f"{name}={os.environ[name]}") in running
    for name in ("DASHSCOPE_API_KEY", "DATABASE_URL")
)
with engine.connect() as db:
    db.execute(text("SET TRANSACTION READ ONLY"))
    schema = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    vector = db.execute(text("SELECT EXISTS(SELECT 1 FROM pg_extension WHERE extname='vector' "
                             "AND extnamespace='public'::regnamespace)")).scalar_one()
    status = {"schema": schema, "credentials_configured": bool(model_key()), "api_config_matches": configured,
              "pgvector_enabled": vector}
    if schema == revision:
        for label, table in (
            ("indexed_roles", "recruitment_role_vectors"), ("article_chunks", "knowledge_chunks"),
            ("queued_roles", "recruitment_index_jobs"), ("queued_articles", "knowledge_index_jobs"),
        ):
            status[label] = db.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
print(json.dumps(status))
"""


def check_units(candidate):
    files = manifest(candidate / "manifest.json")["files"]
    for unit in (INDEX_SERVICE, INDEX_TIMER):
        with Path("/etc/systemd/system", unit).open("rb") as installed:
            if file_digest(installed, "sha256").hexdigest() != files["deploy/pilot/" + unit]:
                raise ValueError(f"The installed {unit} differs from the selected package.")
        override = subprocess.check_output(["systemctl", "show", "-p", "DropInPaths", "--value", unit],
                                           text=True, timeout=5).strip()
        if override:
            raise ValueError(f"The installed {unit} has a local override.")


def inspect(candidate):
    pid = subprocess.check_output(["systemctl", "show", "-p", "MainPID", "--value", "tongyan-pilot.service"],
                                  text=True, timeout=5).strip()
    if not pid.isdecimal() or pid == "0":
        raise ValueError("The active pilot API process was not found.")
    backend = candidate / "backend"
    result = subprocess.run([
        "systemd-run", "--quiet", "--collect", "--wait", "--pipe",
        "--property=User=tongyan-pilot", "--property=Group=tongyan-pilot",
        f"--property=EnvironmentFile={ENVIRONMENT}", "--property=RuntimeMaxSec=15s",
        f"--property=WorkingDirectory={backend}",
        str(backend / ".venv/bin/python"), "-B", "-c", INSPECT, SCHEMA, pid,
    ], capture_output=True, text=True, timeout=22)
    if result.returncode:
        raise ValueError("Could not verify the pilot database and model configuration.")
    return json.loads(result.stdout)


def configure(version, check_only):
    candidate = release(API_ROOT, version)
    check_units(candidate)
    status = inspect(candidate)
    ready = (not MAINTENANCE.exists() and linked_release(API_ROOT) == candidate
             and status["schema"] == SCHEMA and ready_schema() == SCHEMA
             and status["credentials_configured"] and status["api_config_matches"] and status["pgvector_enabled"])
    if check_only:
        return dict(status, ready_to_enable=ready)
    if not ready:
        raise ValueError("The selected 011 API must be running with matching model settings and pgvector.")
    subprocess.run(["systemctl", "daemon-reload"], check=True, timeout=20)
    subprocess.run(["systemctl", "start", INDEX_SERVICE], check=True, timeout=180)
    status = inspect(candidate)
    subprocess.run(["systemctl", "enable", "--now", INDEX_TIMER], check=True, timeout=25)
    subprocess.run(["systemctl", "is-active", "--quiet", INDEX_TIMER], check=True, timeout=5)
    return dict(status, timer_active=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="The prepared 011 release directory")
    parser.add_argument("--check-only", action="store_true", help="Report readiness without starting the worker")
    args = parser.parse_args()
    if os.name != "posix" or os.geteuid() != 0 or not RELEASE_ID.fullmatch(args.version):
        parser.error("Run as root on the pilot host with a valid Git release prefix.")
    try:
        with LOCK.open("a", encoding="ascii") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            print(json.dumps(configure(args.version, args.check_only), sort_keys=True))
    except (OSError, KeyError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Pilot AI activation: {error}\n")


if __name__ == "__main__":
    main()
