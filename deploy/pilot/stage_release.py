"""Verify a Tongyan pilot release and prepare it without activating services."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shutil
import stat
import subprocess
import sys
from zipfile import BadZipFile, ZipFile

REQUIRED_FILES = {
    "backend/app/main.py", "backend/requirements.lock", "backend/alembic.ini",
    "deploy/pilot/nginx-api.conf", "deploy/pilot/tongyan-pilot.service", "deploy/backup.py",
}
ALLOWED_ROOTS = {"backend", "deploy", "docs", "scripts"}
FORBIDDEN_NAMES = {".git", ".env", ".venv", "__pycache__", "node_modules", "dist", "tests"}
HASH = re.compile(r"[a-f0-9]{64}")


def validated_manifest(package):
    members = package.infolist()
    names = [member.filename for member in members]
    if len(set(name.casefold() for name in names)) != len(names):
        raise ValueError("Duplicate archive paths.")
    manifest = json.loads(package.read("manifest.json"))
    if not isinstance(manifest, dict):
        raise ValueError("Invalid release manifest.")
    files = manifest.get("files")
    if manifest.get("kind") != "pilot" or not isinstance(files, dict) or not REQUIRED_FILES <= files.keys():
        raise ValueError("Expected a runtime pilot archive with all required files.")
    if set(names) != set(files) | {"manifest.json"} or "manifest.json" in files:
        raise ValueError("ZIP members do not match the release manifest.")
    for member in members:
        name = member.filename
        mode = stat.S_IFMT(member.external_attr >> 16)
        if member.is_dir() or mode not in {0, stat.S_IFREG}:
            raise ValueError("Archive entries must be regular files.")
        if name == "manifest.json":
            continue
        path = PurePosixPath(name)
        if (path.is_absolute() or path.as_posix() != name or len(path.parts) < 2
                or path.parts[0] not in ALLOWED_ROOTS or any(
                    part.casefold() in FORBIDDEN_NAMES or part in {"..","."} or part.startswith(".")
                    for part in path.parts)
                or "\\" in name or ":" in name or name.endswith((" ",".",".env",".pem",".key",".dump",".htpasswd"))):
            raise ValueError("Unexpected path in release archive.")
        expected = files[name]
        if not isinstance(expected, str) or not HASH.fullmatch(expected):
            raise ValueError("Invalid member SHA-256.")
        with package.open(member) as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != expected:
                raise ValueError(f"Checksum mismatch for {name}.")
    return manifest


def unpack(package, release):
    release.mkdir(mode=0o755, exist_ok=False)
    for member in package.infolist():
        target = release.joinpath(*PurePosixPath(member.filename).parts)
        target.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        with package.open(member) as source, target.open("xb") as output:
            shutil.copyfileobj(source, output)


def prepare_runtime(release):
    backend = release/"backend"
    subprocess.run([sys.executable, "-m", "venv", str(backend/".venv")],check=True)
    folder = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    runtime = backend/".venv"/folder
    subprocess.run([str(runtime), "-m", "pip", "install", "--disable-pip-version-check",
                    "--require-hashes", "--only-binary=:all:", "-r", "requirements.lock"],
                   cwd=backend,check=True,stdout=subprocess.DEVNULL,timeout=600)
    env = dict(os.environ,APP_ORIGIN="http://127.0.0.1:1",
               DATABASE_URL="postgresql+psycopg://stage@127.0.0.1:1/unused",
               JWT_SECRET=secrets.token_urlsafe(48),PYTHONDONTWRITEBYTECODE="1")
    probe = """
import json
from app.main import app, EXPECTED_REVISION
schema = app.openapi()
assert '/tongyan/api/v1/health' in schema['paths'] and EXPECTED_REVISION
print(json.dumps({'schema': EXPECTED_REVISION, 'openapi_paths': len(schema['paths'])}))
"""
    result = subprocess.run([str(runtime),"-c",probe],cwd=backend,env=env,
                            check=True,capture_output=True,text=True,timeout=20)
    return json.loads(result.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",type=Path)
    parser.add_argument("--sha256",required=True,help="The digest obtained from the trusted build machine")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-only",action="store_true")
    mode.add_argument("--release-dir",type=Path)
    args = parser.parse_args()
    digest = args.sha256.lower()
    if not HASH.fullmatch(digest):
        parser.error("--sha256 requires a complete SHA-256 digest.")
    try:
        with args.archive.open("rb") as source:
            if hashlib.file_digest(source,"sha256").hexdigest() != digest:
                raise ValueError("Outer release SHA-256 mismatch.")
            source.seek(0)
            with ZipFile(source) as package:
                manifest = validated_manifest(package)
                result = {"archive_sha256":digest,"files":len(manifest["files"]),"source":manifest.get("source")}
                if not args.check_only:
                    release = args.release_dir.absolute()
                    if release.name in {"current","previous"}:
                        raise ValueError("Select a versioned directory rather than a live release link.")
                    unpack(package,release)
                    result.update(prepare_runtime(release))
                    marker = release/".prepared.json"
                    with marker.open("x",encoding="utf-8") as record:
                        json.dump(result,record,indent=2)
                        record.write("\n")
                    result["release_dir"] = str(release)
    except (OSError,ValueError,KeyError,BadZipFile,subprocess.SubprocessError) as error:
        parser.exit(1,f"Release preparation failed: {error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
