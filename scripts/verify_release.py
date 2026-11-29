"""Build and verify both Tongyan packages against an empty PostgreSQL test database."""
import argparse
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
from zipfile import ZipFile

import httpx
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.exc import ArgumentError, SQLAlchemyError
import uvicorn

from check_pilot_proxy import PAGE_MODULES
import package
import package_api
from serve_live_catalog import ROOT, catalog_app

BACKEND = ROOT / "backend"
PILOT = ROOT / "deploy/pilot"
HOST = "127.0.0.1"
VALIDATION_DATABASE = re.compile(r"tongyan_validation_[a-z0-9_]{1,44}")
VERIFICATION_LOCK = 625435892


def database_url():
    try:
        address = make_url(os.environ.get("DATABASE_URL", ""))
    except ArgumentError:
        raise ValueError("Set DATABASE_URL to an empty Tongyan validation database.") from None
    if address.drivername != "postgresql+psycopg" or not VALIDATION_DATABASE.fullmatch(address.database or ""):
        raise ValueError("DATABASE_URL must use postgresql+psycopg and an isolated tongyan_validation_* database.")
    return address


def require_empty_database(connection, database):
    if connection.execute(text("SELECT current_database()")).scalar_one() != database:
        raise RuntimeError("The PostgreSQL connection did not open the requested validation database.")
    locked = connection.execute(text("SELECT pg_try_advisory_lock(:lock)"), {"lock": VERIFICATION_LOCK}).scalar_one()
    if not locked:
        raise RuntimeError("Another verification is using this database.")
    empty = connection.execute(text("""
        SELECT NOT EXISTS (
            SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname !~ '^pg_'
        )
    """)).scalar_one()
    if not empty:
        raise RuntimeError("The validation database must be empty. Leave existing data in place and use a new database.")
    connection.commit()


def verify_package(script, archive):
    with archive.open("rb") as source:
        digest = file_digest(source, "sha256").hexdigest()
    subprocess.run([sys.executable, str(PILOT / script), str(archive), "--sha256", digest, "--check-only"], check=True)
    return {"file": archive.name, "sha256": digest}


def release_source():
    source = package_api.git_source()
    if not source or source["dirty"]:
        raise ValueError("A release directory requires a clean Git checkout.")
    return source


def write_release_manifest(directory, source, site, api, packages, schema):
    if release_source() != source:
        raise ValueError("The Git checkout changed during verification.")
    for name, archive in (("site", site), ("api", api)):
        with ZipFile(archive) as package_file:
            if json.loads(package_file.read("manifest.json")).get("source") != source:
                raise ValueError(f"{archive.name} does not match the verified Git commit.")
        with archive.open("rb") as archive_file:
            if file_digest(archive_file, "sha256").hexdigest() != packages[name]["sha256"]:
                raise ValueError(f"{archive.name} changed during verification.")
    manifest = directory / "release.json"
    temporary = manifest.with_suffix(".tmp")
    temporary.write_text(json.dumps({"commit": source["commit"], "schema": schema, **packages}, indent=2) + "\n",
                         encoding="utf-8")
    temporary.replace(manifest)
    print(f"Verified release manifest: {manifest}", flush=True)


def check_site(client):
    ready = client.get("/tongyan/api/v1/health")
    ready.raise_for_status()
    health = ready.json()
    schema = health.get("schema")
    if health.get("ready") is not True or not isinstance(schema, str) or not schema:
        raise RuntimeError("The local API is not ready.")
    for name, module in PAGE_MODULES.items():
        response = client.get("/tongyan/" + name)
        response.raise_for_status()
        if module not in response.text:
            raise RuntimeError(f"Packaged route without its live module: {name or 'index.html'}")
    if client.get("/tongyan/missing-script.js").status_code != 404:
        raise RuntimeError("A missing resource did not return 404.")
    print(f"Checked {len(PAGE_MODULES)} packaged page routes and API readiness.", flush=True)
    return schema


def verify_http(site):
    with socket.socket() as listener, TemporaryDirectory(prefix="tongyan-verify-") as staging:
        listener.bind((HOST, 0))
        port = listener.getsockname()[1]
        origin = f"http://{HOST}:{port}"
        reusable_invite = secrets.token_urlsafe(24)
        os.environ.update(APP_ORIGIN=origin, JWT_SECRET=secrets.token_urlsafe(42),
                          TONGYAN_TEST_REUSABLE_INVITE=reusable_invite,
                          TONGYAN_REUSABLE_INVITE_SHA256=sha256(reusable_invite.encode()).hexdigest(),
                          TONGYAN_TEST_DB="1", TONGYAN_TEST_LIVE_HTTP="1")
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, check=True)
        server = uvicorn.Server(uvicorn.Config(catalog_app(site, staging), host=HOST, port=port,
                                               access_log=False, log_level="warning"))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 15
            while thread.is_alive() and not server.started and time.monotonic() < deadline:
                time.sleep(0.05)
            if not server.started:
                raise RuntimeError("The local verification server did not start.")
            with httpx.Client(base_url=origin, trust_env=False, timeout=5) as client:
                schema = check_site(client)
            subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                           cwd=BACKEND, check=True)
        finally:
            server.should_exit = True
            thread.join(timeout=8)
    return schema


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tsc", type=Path, help="Alternate TypeScript compiler location")
    parser.add_argument("--release-dir", type=Path, help="Write the verified pair and manifest to a new directory")
    args = parser.parse_args()
    try:
        address = database_url()
        directory = args.release_dir
        source = release_source() if directory else None
        engine = create_engine(address, connect_args={"connect_timeout": 5})
        try:
            with engine.connect() as connection:
                require_empty_database(connection, address.database)
                if directory:
                    directory.mkdir(parents=True, exist_ok=False)
                site = package.main(live_catalog=True, compiler=args.tsc, output=directory)
                api = package_api.build(output=directory)
                packages = {"site": verify_package("stage_site.py", site),
                            "api": verify_package("stage_release.py", api)}
                schema = verify_http(site)
                if directory:
                    write_release_manifest(directory, source, site, api, packages, schema)
        finally:
            engine.dispose()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, SQLAlchemyError, httpx.HTTPError) as error:
        parser.exit(1, f"Release verification failed: {error}\n")


if __name__ == "__main__":
    main()
