"""Verify a live-catalog package and stage its static files for the HTTPS pilot."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
from zipfile import BadZipFile, ZipFile

from stage_release import HASH

REQUIRED_FILES = {"index.html", "projects.html", "catalog-client.js", "live-ui.js"}
METADATA = {"manifest.json", "DEPLOY.md", "nginx.conf"}
SITE_PATH = re.compile(r"(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.(?:html|css|js|png|webp)")
PUBLIC_DATA_FILES = {"competitions-data.json"}


def verified_manifest(package):
    names = [item.filename for item in package.infolist()]
    if len({name.casefold() for name in names}) != len(names):
        raise ValueError("Duplicate archive paths.")
    manifest = json.loads(package.read("manifest.json"))
    if not isinstance(manifest, dict) or manifest.get("kind") != "live-catalog":
        raise ValueError("Expected a server-backed catalog archive.")
    files = manifest.get("files")
    if not isinstance(files, dict) or not REQUIRED_FILES <= files.keys():
        raise ValueError("Required catalog files are missing.")
    if set(names) != METADATA | {"site/" + path for path in files}:
        raise ValueError("Archive members do not match the catalog manifest.")
    for name, expected in files.items():
        allowed_path = SITE_PATH.fullmatch(name) or name in PUBLIC_DATA_FILES
        if not allowed_path or not isinstance(expected, str) or not HASH.fullmatch(expected):
            raise ValueError("Unexpected catalog path or digest.")
        member = package.getinfo("site/" + name)
        if stat.S_IFMT(member.external_attr >> 16) not in {0, stat.S_IFREG}:
            raise ValueError("Catalog entries must be regular files.")
        with package.open(member) as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != expected:
                raise ValueError(f"Checksum mismatch for {name}.")
    return manifest


def stage(package, manifest, destination):
    if destination.name.lower() in {"current", "previous"}:
        raise ValueError("Choose a new version directory.")
    destination.mkdir(mode=0o755, exist_ok=False)
    public = destination / "public" / "tongyan-pilot"
    for name in manifest["files"]:
        target = public.joinpath(*PurePosixPath(name).parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        with package.open("site/" + name) as source, target.open("xb") as output:
            shutil.copyfileobj(source, output)
    (destination / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--sha256", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-only", action="store_true")
    mode.add_argument("--release-dir", type=Path)
    args = parser.parse_args()
    try:
        with args.archive.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != args.sha256.lower():
                raise ValueError("Outer archive SHA-256 mismatch.")
            source.seek(0)
            with ZipFile(source) as package:
                manifest = verified_manifest(package)
                if args.release_dir is not None:
                    stage(package, manifest, args.release_dir)
        print(json.dumps({"files": len(manifest["files"]), "source": manifest.get("source")}))
    except (BadZipFile, KeyError, OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
