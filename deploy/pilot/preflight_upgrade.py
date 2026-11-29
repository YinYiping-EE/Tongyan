"""Check a staged pilot upgrade and the active database without changing either."""
import argparse
from hashlib import file_digest
import json
import os
from pathlib import Path, PurePosixPath
import subprocess

from activate_release import (API_ROOT, COMMIT, RELEASE_ID, SITE_ROOT, linked_release, manifest,
                              prepared_release, ready_schema, release)


DATABASE_PROBE = """
import json
import os
from pathlib import Path
import sys

from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

revision, target, pid = sys.argv[1:]
url = os.environ["DATABASE_URL"]
live_environment = Path(f"/proc/{pid}/environ").read_bytes().split(bytes(1))
if b"DATABASE_URL=" + os.fsencode(url) not in live_environment:
    raise SystemExit("The API process has a different database configuration from the service file.")
script = ScriptDirectory("migrations")
if script.get_current_head() != target:
    raise SystemExit("The installed migrations differ from the release manifest.")
chain = [step.revision for step in reversed(list(script.iterate_revisions(target, revision)))]
if not chain:
    raise SystemExit("No forward migration path was found.")

with create_engine(url, connect_args={"connect_timeout": 3}).connect() as db:
    db.execute(text("SET TRANSACTION READ ONLY"))
    if db.execute(text("SELECT version_num FROM public.alembic_version")).scalars().all() != [revision]:
        raise SystemExit("The API and its configured database report different schemas.")
    details = dict(db.execute(text('''
        SELECT datname AS database, pg_database_size(datname) AS database_bytes,
            datdba = current_user::regrole
                AND datconnlimit = -1
                AND NOT EXISTS (
                    SELECT 1 FROM aclexplode(coalesce(datacl, acldefault('d', datdba))) AS acl_item
                    WHERE acl_item.grantee <> datdba
                ) AND (
                    SELECT array_agg(privilege_type ORDER BY privilege_type)
                    FROM aclexplode(datacl) WHERE grantee = datdba AND grantor = datdba
                ) = ARRAY['CONNECT', 'CREATE', 'TEMPORARY'] AND NOT EXISTS (
                    SELECT 1 FROM pg_db_role_setting WHERE setdatabase = pg_database.oid
                ) AS clone_policy_matches,
            CASE WHEN EXISTS (SELECT 1 FROM pg_extension WHERE extname='vector'
                AND extnamespace='public'::regnamespace) THEN 'enabled'
                WHEN EXISTS (SELECT 1 FROM pg_available_extensions WHERE name='vector') THEN 'available'
                ELSE 'unavailable' END AS pgvector
        FROM pg_database WHERE datname=current_database()
    ''')).mappings().one())
print(json.dumps(dict(details, migrations=chain)))
"""


def verify_files(directory, files):
    if not isinstance(files, dict) or not files:
        raise ValueError("The staged release has no file digests.")
    for name, expected in files.items():
        path = PurePosixPath(name)
        if path.is_absolute() or path.as_posix() != name or ".." in path.parts or "\\" in name:
            raise ValueError("Invalid staged release path.")
        source = directory.joinpath(*path.parts)
        if not source.is_file() or source.resolve() != source:
            raise ValueError(f"Missing or redirected staged file: {name}")
        with source.open("rb") as handle:
            if file_digest(handle, "sha256").hexdigest() != expected:
                raise ValueError(f"Checksum mismatch for {name}.")
    return len(files)


def verify_rollback(api, site, schema):
    prepared = manifest(api / ".prepared.json")
    if prepared.get("schema") != schema or not (api / "backend/.venv/bin/python").is_file():
        raise ValueError("The current API runtime cannot serve as a rollback target.")
    count = []
    for directory, kind, assets in ((api, "pilot", api), (site, "live-catalog", site / "public/tongyan-pilot")):
        metadata = manifest(directory / "manifest.json")
        source = metadata.get("source")
        commit = source.get("commit") if isinstance(source, dict) else None
        if (metadata.get("kind") != kind or not isinstance(commit, str)
                or not COMMIT.fullmatch(commit) or not commit.startswith(directory.name)
                or source.get("dirty") is not False):
            raise ValueError(f"The rollback manifest does not match release {directory.name}.")
        if directory == api and prepared.get("source") != source:
            raise ValueError("The current API preparation record differs from its rollback manifest.")
        count.append(verify_files(assets, metadata.get("files")))
    return tuple(count)


def preflight(version):
    api, site = release(API_ROOT, version), release(SITE_ROOT, version)
    old_api, old_site = linked_release(API_ROOT), linked_release(SITE_ROOT)
    commit, target = prepared_release(api, site, version)
    current = ready_schema()
    if current == target:
        raise ValueError("The staged release uses the running schema. Use the same-schema preflight.")
    rollback_api_count, rollback_site_count = verify_rollback(old_api, old_site, current)
    api_manifest, site_manifest = manifest(api / "manifest.json"), manifest(site / "manifest.json")
    if api_manifest.get("source") != site_manifest["source"]:
        raise ValueError("The installed API manifest does not match the staged release.")
    api_count = verify_files(api, api_manifest.get("files"))
    site_count = verify_files(site / "public/tongyan-pilot", site_manifest.get("files"))

    backend = api / "backend"
    pid = subprocess.check_output(["systemctl", "show", "-p", "MainPID", "--value", "tongyan-pilot.service"],
                                  text=True, timeout=5).strip()
    if not pid.isdecimal() or pid == "0":
        raise RuntimeError("The active API process could not be identified.")
    if Path(f"/proc/{pid}/cwd").resolve(strict=True) != old_api / "backend":
        raise RuntimeError("The active API process does not use the current rollback directory.")
    check = subprocess.run(
        ["systemd-run", "--quiet", "--collect", "--wait", "--pipe",
         "--property=User=tongyan-pilot", "--property=Group=tongyan-pilot",
         "--property=EnvironmentFile=/etc/tongyan-pilot/api.env",
         "--property=NoNewPrivileges=yes", "--property=RuntimeMaxSec=15s",
         f"--property=WorkingDirectory={backend}", str(backend / ".venv/bin/python"),
         "-B", "-c", DATABASE_PROBE, current, target, pid],
        capture_output=True, text=True, timeout=25,
    )
    if check.returncode:
        raise RuntimeError("Could not verify the configured database and the candidate's forward migration path.")
    details = json.loads(check.stdout)
    if not details["clone_policy_matches"]:
        raise ValueError("The active database has additional permissions or settings. Reconcile them before cloning.")
    if linked_release(API_ROOT) != old_api or linked_release(SITE_ROOT) != old_site:
        raise RuntimeError("The live release changed during the preflight.")
    return dict(details, candidate=commit, previous_api=old_api.name, previous_site=old_site.name,
                current_schema=current, target_schema=target, api_files=api_count, site_files=site_count,
                rollback_api_files=rollback_api_count, rollback_site_files=rollback_site_count)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="Staged directory name matching the Git commit prefix")
    args = parser.parse_args()
    if not RELEASE_ID.fullmatch(args.version):
        parser.error("Choose a valid staged Git prefix.")
    if os.name != "posix" or os.geteuid() != 0:
        parser.error("Run on the Ubuntu pilot host as root.")
    try:
        print(json.dumps(preflight(args.version), sort_keys=True))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Upgrade preflight: {error}\n")


if __name__ == "__main__":
    main()
