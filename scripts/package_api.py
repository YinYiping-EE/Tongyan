"""Build a source-only Tongyan pilot release archive."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]


def build(rehearsal=False):
    files = [
        "backend/alembic.ini", "backend/requirements.txt", "backend/requirements.lock",
        "backend/migrations/env.py", "backend/migrations/script.py.mako",
        "deploy/backup.py", "docs/W6-试用部署与验收.md", "docs/W7-招募维护与版本联调.md",
        "docs/W8-规则推荐与团队覆盖联调.md",
        "scripts/benchmark_catalog.py", "scripts/check_restore.py", "scripts/check_pilot_proxy.py",
        "scripts/pull_backup.py",
    ]
    for directory, pattern in (("backend/app","*.py"),("backend/migrations/versions","*.py"),("deploy/pilot","*")):
        files.extend(path.relative_to(ROOT).as_posix() for path in (ROOT/directory).glob(pattern) if path.is_file())
    if rehearsal:
        files.append("scripts/w1_scenario.py")
        files.extend(path.relative_to(ROOT).as_posix() for path in (ROOT/"backend/tests").glob("test_*.py"))
    entries = {name:(ROOT/name).read_bytes() for name in sorted(files)}
    stamp = datetime.now(timezone.utc)
    manifest = {"created_at":stamp.isoformat(),"files":{name:sha256(body).hexdigest() for name,body in entries.items()}}
    output = ROOT/"dist"
    output.mkdir(exist_ok=True)
    kind = "rehearsal" if rehearsal else "pilot"
    archive = output/f"tongyan-{kind}-api-{stamp.strftime('%Y%m%dT%H%M%S%fZ')}.zip"
    with ZipFile(archive,"w",ZIP_DEFLATED) as package:
        for name,body in entries.items():
            package.writestr(name,body)
        package.writestr("manifest.json",json.dumps(manifest,indent=2)+"\n")
    print(archive)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rehearsal", action="store_true", help="Include non-AI test sources and fixture generator")
    build(parser.parse_args().rehearsal)
