"""Activate prepared Tongyan releases that use the currently running database schema."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time
from urllib.request import urlopen
from uuid import uuid4

API_ROOT = Path("/opt/tongyan-pilot")
SITE_ROOT = Path("/opt/websites/tongyan-pilot")
LOCK = Path("/run/lock/tongyan-pilot-rollout.lock")
HEALTH = "http://127.0.0.1:8014/tongyan/api/v1/health"
UNIT = "tongyan-pilot.service"
RELEASE_ID = re.compile(r"[a-f0-9]{7,40}")
COMMIT = re.compile(r"[a-f0-9]{40}")


def manifest(path):
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Invalid manifest: {path}")
    return value


def release(root, version):
    target = root / "releases" / version
    if not target.is_dir() or target.resolve() != target:
        raise ValueError(f"Release directory missing or redirected: {target}")
    return target


def linked_release(root):
    current = root / "current"
    if not current.is_symlink():
        raise ValueError(f"Expected a live release link at {current}")
    target = current.resolve(strict=True)
    if target.parent != root / "releases" or not RELEASE_ID.fullmatch(target.name):
        raise ValueError(f"Live release link points outside {root / 'releases'}")
    return target


def prepared_release(api, site, version):
    api_manifest = manifest(api / ".prepared.json")
    site_manifest = manifest(site / "manifest.json")
    source = api_manifest.get("source")
    commit = source.get("commit") if isinstance(source, dict) else None
    if (not isinstance(source, dict) or source != site_manifest.get("source")
            or source.get("dirty") is not False
            or not isinstance(commit, str) or not COMMIT.fullmatch(commit) or not commit.startswith(version)):
        raise ValueError("The prepared API and site must contain the same clean Git commit.")
    schema = api_manifest.get("schema")
    if not isinstance(schema, str) or not schema or site_manifest.get("kind") != "live-catalog":
        raise ValueError("Expected a prepared API and server-backed catalog.")
    if not (api / "backend/.venv/bin/python").is_file() or not (site / "public/tongyan-pilot/index.html").is_file():
        raise ValueError("The prepared runtime or staged site is incomplete.")
    return commit, schema


def ready_schema():
    last_error = None
    for attempt in range(10):
        try:
            with urlopen(HEALTH, timeout=2) as response:
                if response.url != HEALTH or response.status != 200:
                    raise ValueError("Local health endpoint returned an unexpected response.")
                result = json.load(response)
            if isinstance(result, dict) and result.get("ready") is True and isinstance(result.get("schema"), str):
                return result["schema"]
            raise ValueError("Local health endpoint is not ready.")
        except (OSError, ValueError) as error:
            last_error = error
            if attempt < 9:
                time.sleep(1)
    raise RuntimeError(f"Local API health check failed: {last_error}")


def switch(current, target):
    candidate = current.with_name(f".current-{uuid4().hex}")
    candidate.symlink_to(target)
    try:
        candidate.replace(current)
    finally:
        candidate.unlink(missing_ok=True)


def restart_api():
    subprocess.run(["systemctl", "restart", UNIT], check=True, timeout=40)


def require_schema(expected):
    running = ready_schema()
    if running != expected:
        raise RuntimeError(f"Running schema {running} differs from prepared schema {expected}.")


def activate(api_root, site_root, version, *, check_only=False):
    api, site = release(api_root, version), release(site_root, version)
    old_api, old_site = linked_release(api_root), linked_release(site_root)
    commit, schema = prepared_release(api, site, version)
    require_schema(schema)
    result = {"commit": commit, "schema": schema, "previous_api": old_api.name, "previous_site": old_site.name}
    if check_only:
        return dict(result, status="ready_to_activate")
    if (api, site) == (old_api, old_site):
        return dict(result, status="already_current")

    api_current, site_current = api_root / "current", site_root / "current"
    api_changed = False
    try:
        if api != old_api:
            switch(api_current, api)
            api_changed = True
            restart_api()
            require_schema(schema)
        if site != old_site:
            switch(site_current, site)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        try:
            if linked_release(site_root) != old_site:
                switch(site_current, old_site)
            if api_changed:
                switch(api_current, old_api)
                restart_api()
                require_schema(schema)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as rollback_error:
            raise RuntimeError(f"Activation failed ({error}); rollback failed ({rollback_error}).") from error
        raise RuntimeError(f"Activation failed; previous release restored ({error}).") from error
    return dict(result, status="activated")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="Staged directory name matching the Git commit prefix")
    parser.add_argument("--check-only", action="store_true", help="Check candidate and schema without switching or restarting")
    args = parser.parse_args()
    if not RELEASE_ID.fullmatch(args.version):
        parser.error("Choose the staged release's 7–40 character lowercase Git prefix.")
    if os.name != "posix" or os.geteuid() != 0:
        parser.error("Run on the Ubuntu pilot host as root.")
    try:
        if args.check_only:
            result = activate(API_ROOT, SITE_ROOT, args.version, check_only=True)
        else:
            import fcntl

            with LOCK.open("a", encoding="ascii") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                result = activate(API_ROOT, SITE_ROOT, args.version)
        print(json.dumps(result, sort_keys=True))
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"Pilot release: {error}\n")


if __name__ == "__main__":
    main()
