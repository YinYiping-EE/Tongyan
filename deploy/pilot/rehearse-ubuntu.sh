#!/usr/bin/env bash
# Temporary Ubuntu 24.04 rehearsal. No packages or system services are installed.
set -euo pipefail

if [[ ${EUID} != 0 || $# != 1 ]]; then
    printf 'Usage (root): bash rehearse-ubuntu.sh /path/to/tongyan-rehearsal-api.zip\n' >&2
    exit 2
fi

archive=$(realpath -e -- "$1")
scratch=$(mktemp -d /tmp/tongyan-rehearsal.XXXXXXXX)
chmod 0755 "$scratch"
mkdir "$scratch/pg" "$scratch/source"
install -d -m 0755 -o _apt "$scratch/packages"
install -d -m 0700 "$scratch/logs"
install -d -m 0700 -o nobody -g nogroup "$scratch/data" "$scratch/socket" "$scratch/run" "$scratch/backup"
cd "$scratch"

pg_started=0
api_pid=''
cleanup() {
    if [[ -n "$api_pid" ]]; then
        kill "$api_pid" 2>/dev/null || true
        wait "$api_pid" 2>/dev/null || true
    fi
    if [[ "$pg_started" == 1 ]]; then
        runuser -u nobody --preserve-environment -- "$pg_bin/pg_ctl" -D "$scratch/data" -m fast -w stop >/dev/null
    fi
    printf 'Rehearsal files: %s\n' "$scratch"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

python3 - "$archive" "$scratch/source" <<'PY'
import hashlib
import json
from pathlib import PurePosixPath
import sys
from zipfile import ZipFile

with ZipFile(sys.argv[1]) as z:
    files = json.loads(z.read("manifest.json"))["files"]
    if set(z.namelist()) != (set(files) | {"manifest.json"}) or len(z.namelist()) != len(files)+1:
        raise SystemExit("Archive manifest does not cover exactly the ZIP members.")
    if "backend/tests/test_w2.py" not in files:
        raise SystemExit("Use the rehearsal archive produced with package_api.py --rehearsal.")
    for name, digest in files.items():
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
            raise SystemExit("Invalid archive path.")
        if hashlib.sha256(z.read(name)).hexdigest() != digest:
            raise SystemExit("Archive file digest mismatch.")
    z.extractall(sys.argv[2])
PY

(
    cd "$scratch/packages"
    apt-get download postgresql-16 postgresql-client-16 libpq5 libllvm17t64
    for package in ./*.deb; do
        dpkg-deb -x "$package" "$scratch/pg"
    done
)
pg_bin="$scratch/pg/usr/lib/postgresql/16/bin"
export PATH="$pg_bin:$PATH"
export LD_LIBRARY_PATH="$scratch/pg/usr/lib/x86_64-linux-gnu"
pg_ctl --version
init=("$pg_bin/initdb" -D "$scratch/data" -U nobody --auth=peer --no-locale --encoding=UTF8)
runuser -u nobody --preserve-environment -- "${init[@]}" >/dev/null
pg_options="-c listen_addresses='' -c unix_socket_directories=$scratch/socket -c shared_buffers=64MB -c max_connections=25"
pg_start=("$pg_bin/pg_ctl" -D "$scratch/data" -l "$scratch/run/postgres.log" -o "$pg_options" -w start)
runuser -u nobody --preserve-environment -- "${pg_start[@]}" >/dev/null
pg_started=1

export PGHOST="$scratch/socket" PGUSER=nobody PGPORT=5432 PGDATABASE=tongyan_validation_cloud
runuser -u nobody --preserve-environment -- createdb "$PGDATABASE"
export DATABASE_URL="postgresql+psycopg:///$PGDATABASE?host=$PGHOST"
export PYTHONDONTWRITEBYTECODE=1
export JWT_SECRET
JWT_SECRET=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')
if [[ -n "$(ss -H -ltn 'sport = :18114')" ]]; then
    printf 'Loopback rehearsal port 18114 is occupied.\n' >&2
    exit 2
fi
export APP_ORIGIN=http://127.0.0.1:18114

cd "$scratch/source/backend"
python3 -m venv .venv
py="$PWD/.venv/bin/python"
"$py" -m pip install --disable-pip-version-check --require-hashes --only-binary=:all: -r requirements.lock >/dev/null
"$py" -m pip install --disable-pip-version-check pytest httpx >/dev/null
runuser -u nobody --preserve-environment -- "$py" -m alembic upgrade head
runuser -u nobody --preserve-environment -- "$py" -m app.seed_catalog --database "$PGDATABASE"
api=("$py" -m uvicorn app.main:app --host 127.0.0.1 --port 18114 --workers 1 --no-access-log)
runuser -u nobody --preserve-environment -- "${api[@]}" >"$scratch/logs/api.log" 2>&1 &
api_pid=$!

ready=0
for _ in $(seq 1 20); do
    if curl -fsS --max-time 2 "$APP_ORIGIN/tongyan/api/v1/health" -o "$scratch/logs/ready.json" 2>/dev/null; then
        ready=1
        break
    fi
    if ! kill -0 "$api_pid" 2>/dev/null; then
        break
    fi
    sleep 1
done
if [[ "$ready" != 1 ]]; then
    printf 'Rehearsal server did not become ready. See api.log.\n' >&2
    exit 1
fi
printf 'Rehearsal health: '
cat "$scratch/logs/ready.json"
printf '\n'
"$py" ../scripts/benchmark_catalog.py "$APP_ORIGIN"
export TONGYAN_TEST_DB=1 TONGYAN_TEST_LIVE_HTTP=1
runuser -u nobody --preserve-environment -- "$py" -m pytest -q -p no:cacheprovider --tb=short

backup=$(runuser -u nobody --preserve-environment -- "$py" ../deploy/backup.py "$scratch/backup")
runuser -u nobody --preserve-environment -- createdb tongyan_restored_cloud
restore=(pg_restore --exit-on-error --single-transaction --no-owner --no-acl --dbname=tongyan_restored_cloud "$backup")
runuser -u nobody --preserve-environment -- "${restore[@]}"
runuser -u nobody --preserve-environment -- "$py" ../scripts/check_restore.py "$PGDATABASE" tongyan_restored_cloud
