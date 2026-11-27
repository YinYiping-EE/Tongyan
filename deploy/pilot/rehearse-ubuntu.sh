#!/usr/bin/env bash
# Temporary Ubuntu 24.04 rehearsal. No packages or system services are installed.
set -euo pipefail

if [[ ${EUID} != 0 || $# != 3 ]]; then
    printf 'Usage (root): bash rehearse-ubuntu.sh REHEARSAL_API_ZIP LIVE_CATALOG_ZIP LIVE_CATALOG_SHA256\n' >&2
    exit 2
fi

archive=$(realpath -e -- "$1")
site_archive=$(realpath -e -- "$2")
site_sha256=$3
scratch=$(mktemp -d /tmp/tongyan-rehearsal.XXXXXXXX)
chmod 0755 "$scratch"
mkdir "$scratch/pg" "$scratch/source"
install -d -m 0755 -o _apt "$scratch/packages"
install -d -m 0700 "$scratch/logs"
install -d -m 0700 -o nobody -g nogroup "$scratch/data" "$scratch/socket" "$scratch/run" "$scratch/backup"
cd "$scratch"

pg_started=0
api_pid=''
nginx_pid=''
stop_api() {
    if [[ -n "$api_pid" ]]; then
        kill "$api_pid" 2>/dev/null || true
        wait "$api_pid" 2>/dev/null || true
        api_pid=''
    fi
}
cleanup() {
    if [[ -n "$nginx_pid" ]]; then
        kill -QUIT "$nginx_pid" 2>/dev/null || true
        wait "$nginx_pid" 2>/dev/null || true
    fi
    stop_api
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
(umask 022; python3 "$scratch/source/deploy/pilot/stage_site.py" "$site_archive" \
    --sha256 "$site_sha256" --release-dir "$scratch/site")

(
    cd "$scratch/packages"
    apt-get download postgresql-16 postgresql-client-16 postgresql-16-pgvector libpq5 libllvm17t64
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

export PGHOST="$scratch/socket" PGUSER=nobody PGPORT=5432 PGDATABASE=tongyan_validation_catalog_cloud
runuser -u nobody --preserve-environment -- createdb "$PGDATABASE"
export DATABASE_URL="postgresql+psycopg:///$PGDATABASE?host=$PGHOST"
export PYTHONDONTWRITEBYTECODE=1
export JWT_SECRET
JWT_SECRET=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')
if [[ -n "$(ss -H -ltn '( sport = :18114 or sport = :18443 )')" ]]; then
    printf 'A loopback rehearsal port (18114 or 18443) is occupied.\n' >&2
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

start_api() {
    runuser -u nobody --preserve-environment -- "${api[@]}" >"$scratch/logs/$1.log" 2>&1 &
    api_pid=$!
    local health=(curl -fsS --max-time 2 http://127.0.0.1:18114/tongyan/api/v1/health)
    for _ in $(seq 1 20); do
        if "${health[@]}" -o "$scratch/logs/ready.json" 2>/dev/null; then
            return
        fi
        if ! kill -0 "$api_pid" 2>/dev/null; then
            break
        fi
        sleep 1
    done
    printf 'Rehearsal API did not become ready. See %s.log.\n' "$1" >&2
    return 1
}

start_api api-load
printf 'Rehearsal health: '
cat "$scratch/logs/ready.json"
printf '\n'
"$py" ../scripts/benchmark_catalog.py "$APP_ORIGIN"
stop_api

export PGDATABASE=tongyan_validation_cloud
export DATABASE_URL="postgresql+psycopg:///$PGDATABASE?host=$PGHOST"
runuser -u nobody --preserve-environment -- createdb "$PGDATABASE"
runuser -u nobody --preserve-environment -- "$py" -m alembic upgrade head
start_api api-http
export TONGYAN_TEST_DB=1 TONGYAN_TEST_LIVE_HTTP=1
runuser -u nobody --preserve-environment -- "$py" -m pytest -q -p no:cacheprovider --tb=short

export TONGYAN_RECOVERY_INVITE
TONGYAN_RECOVERY_INVITE=$(runuser -u nobody --preserve-environment -- "$py" -m app.invites)
export TONGYAN_SMOKE_RETIRED_SESSION
TONGYAN_SMOKE_RETIRED_SESSION=$("$py" - <<'PY'
import os
import secrets

import httpx

credentials = {"username": "recovery" + secrets.token_hex(5), "password": secrets.token_urlsafe(22) + "a1"}
origin = os.environ["APP_ORIGIN"]
with httpx.Client(base_url=origin + "/tongyan/api/v1", headers={"Origin": origin}, trust_env=False) as client:
    client.post("auth/register", json=dict(credentials, invite_code=os.environ["TONGYAN_RECOVERY_INVITE"])).raise_for_status()
    client.post("auth/login", json=credentials).raise_for_status()
    assert client.get("auth/me").raise_for_status().json()["username"] == credentials["username"]
    print(client.cookies["tongyan_session"])
PY
)
unset TONGYAN_RECOVERY_INVITE

backup=$(runuser -u nobody --preserve-environment -- "$py" ../deploy/backup.py "$scratch/backup")
archive_contents=$(runuser -u nobody --preserve-environment -- pg_restore --list "$backup")
if [[ "$archive_contents" == *"TABLE DATA public sessions "* ]]; then
    printf 'The backup contains session data.\n' >&2
    exit 1
fi
backup_line=$(runuser -u nobody --preserve-environment -- sha256sum "$backup")
backup_sha=${backup_line%% *}

# Recover into a separate database and rerun the pilot against the recovered copy.
stop_api
recovery_started=$SECONDS
restored=tongyan_restored_cloud
runuser -u nobody --preserve-environment -- createdb "$restored"
schema=$(runuser -u nobody --preserve-environment -- psql -XAtq -c 'SELECT version_num FROM public.alembic_version')
restore=(runuser -u nobody --preserve-environment -- "$py" ../deploy/restore_backup.py
         "$backup" --database "$restored" --sha256 "$backup_sha")
if "${restore[@]}" --expected-schema invalid_schema >"$scratch/logs/restore-mismatch.log" 2>&1; then
    printf 'A mismatched revision was accepted.\n' >&2
    exit 1
fi
if ! grep -q 'Unexpected backup schema revision' "$scratch/logs/restore-mismatch.log"; then
    cat "$scratch/logs/restore-mismatch.log" >&2
    exit 1
fi
# The same recovery database must be reusable after the failed transaction.
"${restore[@]}" --expected-schema "$schema"
runuser -u nobody --preserve-environment -- "$py" ../scripts/check_restore.py "$PGDATABASE" "$restored"
export DATABASE_URL="postgresql+psycopg:///$restored?host=$PGHOST"
recovered_backup=$(runuser -u nobody --preserve-environment -- "$py" ../deploy/backup.py \
    "$scratch/backup" --use-database-url)
recovered_contents=$(runuser -u nobody --preserve-environment -- pg_restore --list "$recovered_backup")
if ! grep -Eq "^;[[:space:]]*dbname: $restored$" <<< "$recovered_contents"; then
    printf 'Backup did not follow the API to the recovery database.\n' >&2
    exit 1
fi
export PGDATABASE="$restored"
# Keep the rehearsal signing key to verify that recovery alone invalidates the old session.
export APP_ORIGIN=https://127.0.0.1:18443
start_api api-https

mkdir "$scratch/proxy"
cat >"$scratch/proxy/tls.cnf" <<'EOF'
[req]
prompt = no
distinguished_name = name
x509_extensions = extensions
[name]
CN = Tongyan loopback rehearsal
[extensions]
basicConstraints = critical,CA:TRUE
keyUsage = critical,keyCertSign,digitalSignature,keyEncipherment
subjectKeyIdentifier = hash
subjectAltName = IP:127.0.0.1
EOF
tls_args=(req -x509 -newkey rsa:2048 -nodes -days 1 -config "$scratch/proxy/tls.cnf"
          -keyout "$scratch/proxy/test-key.pem" -out "$scratch/proxy/test-cert.pem")
openssl "${tls_args[@]}" 2>"$scratch/logs/tls.log"
chmod 0600 "$scratch/proxy/test-key.pem"

route_edits=(-e "s#/opt/websites/tongyan-pilot/current/public#$scratch/site/public#"
             -e "s#/opt/tongyan-pilot/\.maintenance#$scratch/proxy/maintenance#"
             -e 's#127.0.0.1:8014#127.0.0.1:18114#')
sed "${route_edits[@]}" ../deploy/pilot/nginx-api.conf >"$scratch/proxy/route.conf"

cat >"$scratch/proxy/nginx.conf" <<EOF
daemon off;
user nobody nogroup;
worker_processes 1;
pid $scratch/logs/nginx.pid;
events { worker_connections 256; }
http {
    include /etc/nginx/mime.types;
    default_type application/octet-stream;
    access_log off;
    client_body_temp_path $scratch/run/client;
    proxy_temp_path $scratch/run/proxy;
    fastcgi_temp_path $scratch/run/fastcgi;
    uwsgi_temp_path $scratch/run/uwsgi;
    scgi_temp_path $scratch/run/scgi;
    server {
        listen 127.0.0.1:18443 ssl;
        server_name 127.0.0.1;
        ssl_certificate $scratch/proxy/test-cert.pem;
        ssl_certificate_key $scratch/proxy/test-key.pem;
        include $scratch/proxy/route.conf;
    }
}
EOF
nginx_args=(-p "$scratch/proxy/" -c nginx.conf -e "$scratch/logs/nginx.log")
nginx "${nginx_args[@]}" -t
nginx "${nginx_args[@]}" &
nginx_pid=$!

export TONGYAN_SMOKE_OWNER_CODE TONGYAN_SMOKE_STUDENT_CODE
TONGYAN_SMOKE_OWNER_CODE=$(runuser -u nobody --preserve-environment -- "$py" -m app.invites)
TONGYAN_SMOKE_STUDENT_CODE=$(runuser -u nobody --preserve-environment -- "$py" -m app.invites)
touch "$scratch/proxy/maintenance"
"$py" ../scripts/check_pilot_proxy.py "$APP_ORIGIN" --ca "$scratch/proxy/test-cert.pem" --maintenance
rm -- "$scratch/proxy/maintenance"
"$py" ../scripts/check_pilot_proxy.py "$APP_ORIGIN" --ca "$scratch/proxy/test-cert.pem"
printf 'Recovery to verified HTTPS flow: %s seconds\n' "$((SECONDS-recovery_started))"
