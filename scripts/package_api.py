"""Build a source-only Tongyan pilot release archive."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
PILOT_FILES = (
    "activate_release.py", "check-host.sh", "enable_pilot_ai.py", "nginx-api.conf", "preflight_upgrade.py", "prepare_upgrade_env.py",
    "rehearse-ubuntu.sh", "rollout_011.sh", "stage_release.py", "stage_site.py",
    "tongyan-pilot.service", "tongyan-pilot-backup.service", "tongyan-pilot-backup.timer",
    "tongyan-pilot-knowledge.service", "tongyan-pilot-knowledge.timer",
)


def git_source():
    def read(*args):
        return subprocess.check_output(["git",*args],cwd=ROOT,text=True,stderr=subprocess.DEVNULL).strip()

    try:
        return {"commit":read("rev-parse","HEAD"),"dirty":bool(read("status","--porcelain"))}
    except (OSError,subprocess.CalledProcessError):
        return None


def build(rehearsal=False, *, output=None):
    files = [
        "backend/alembic.ini", "backend/requirements.txt", "backend/requirements.lock",
        "backend/migrations/env.py", "backend/migrations/script.py.mako",
        "deploy/backup.py", "deploy/restore_backup.py", "docs/W5-社团内容与审核联调.md", "docs/W6-试用部署与验收.md",
        "docs/W7-招募维护与版本联调.md",
        "docs/W8-规则推荐与团队覆盖联调.md",
        "scripts/benchmark_catalog.py", "scripts/check_restore.py", "scripts/check_pilot_proxy.py",
        "scripts/pull_backup.py",
    ]
    files.extend(f"deploy/pilot/{name}" for name in PILOT_FILES)
    for directory, pattern in (("backend/app","*.py"),("backend/migrations/versions","*.py")):
        files.extend(path.relative_to(ROOT).as_posix() for path in (ROOT/directory).glob(pattern) if path.is_file())
    if rehearsal:
        files.append("scripts/w1_scenario.py")
        files.extend(path.relative_to(ROOT).as_posix() for path in (ROOT/"backend/tests").glob("test_*.py"))
    entries = {name:(ROOT/name).read_bytes() for name in sorted(files)}
    stamp = datetime.now(timezone.utc)
    output = output if output is not None else ROOT/"dist"
    output.mkdir(exist_ok=True)
    kind = "rehearsal" if rehearsal else "pilot"
    manifest = {"created_at":stamp.isoformat(),"kind":kind,"source":git_source(),
                "files":{name:sha256(body).hexdigest() for name,body in entries.items()}}
    archive = output/f"tongyan-{kind}-api-{stamp.strftime('%Y%m%dT%H%M%S%fZ')}.zip"
    with ZipFile(archive,"w",ZIP_DEFLATED) as package:
        for name,body in entries.items():
            package.writestr(name,body)
        package.writestr("manifest.json",json.dumps(manifest,indent=2)+"\n")
    return archive


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rehearsal", action="store_true", help="Include non-AI test sources and fixture generator")
    print(build(parser.parse_args().rehearsal))
