#!/usr/bin/env bash
# Cut over the pilot to 011 using a new database cloned from the stopped 008 service.
set -euo pipefail
umask 077

if [[ $# != 3 ]]; then
    printf 'Usage: rollout_011.sh --check-only|--apply VERSION SITE_ARCHIVE\n' >&2
    exit 2
fi
mode=$1
version=$2
archive=$(realpath -e -- "$3")
[[ "$mode" == --check-only || "$mode" == --apply ]]
[[ "$version" =~ ^[0-9a-f]{7,40}$ ]]
[[ "$EUID" -eq 0 ]]

api_root=/opt/tongyan-pilot
site_root=/opt/websites/tongyan-pilot
api_unit=tongyan-pilot.service
backup_unit=tongyan-pilot-backup.service
knowledge_timer=tongyan-pilot-knowledge.timer
api_env=/etc/tongyan-pilot/api.env
marker=$api_root/.maintenance
api=$api_root/releases/$version
site=$site_root/releases/$version
python=$api/backend/.venv/bin/python
target_schema=011_recruitment_vectors
old_schema=008_resource_link_status
origin=https://47.117.170.115
stage_env=
rollback_dir=
marker_token=
api_stopped=0
config_switched=0

exec 9>/run/lock/tongyan-pilot-rollout.lock
flock -n 9
test ! -e "$marker"
test ! -L "$marker"
test "$(systemctl is-active "$api_unit")" = active
test "$(systemctl show "$backup_unit" -p ActiveState --value)" = inactive
test "$(systemctl show "$knowledge_timer" -p ActiveState --value)" = inactive

plan=$(python3 -B "$api_root/ops/preflight_upgrade.py" "$version")
readarray -t planned < <(python3 -c '
import json, sys
data = json.load(sys.stdin)
assert data["current_schema"] == "008_resource_link_status"
assert data["target_schema"] == "011_recruitment_vectors"
assert data["database"] == "tongyan_pilot"
assert data["pgvector"] in {"available", "enabled"}
print(data["previous_api"])
print(data["previous_site"])
' <<<"$plan")
test "${#planned[@]}" = 2
old_api=$api_root/releases/${planned[0]}
old_site=$site_root/releases/${planned[1]}
test -d "$old_api" && test -d "$old_site"

python3 -B - "$archive" "$site/manifest.json" <<'PY'
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

expected = json.loads(Path(sys.argv[2]).read_text())
with ZipFile(sys.argv[1]) as package:
    assert json.loads(package.read("manifest.json")) == expected
    for path, digest in expected["files"].items():
        assert sha256(package.read("site/" + path)).hexdigest() == digest
PY
database=tongyan_pilot_011_$(date -u +%Y%m%d%H%M%S)
prepare=(python3 -B "$api_root/ops/prepare_upgrade_env.py" "$database")
"${prepare[@]}" --check-only
if [[ "$mode" == --check-only ]]; then
    printf '%s\n' "$plan"
    exit 0
fi

switch_link() {
    python3 -B - "$api_root/ops" "$1" "$2" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
from activate_release import switch
switch(Path(sys.argv[2]), Path(sys.argv[3]))
PY
}

require_schema() {
    python3 -B - "$api_root/ops" "$1" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from activate_release import require_schema
require_schema(sys.argv[2])
PY
}

restore_environment() {
    install -m 0600 -- "$rollback_dir/api.env" "$rollback_dir/restore.env" &&
        mv -f -- "$rollback_dir/restore.env" "$api_env"
}

finish() {
    local status=$?
    trap - EXIT
    if [[ -n "$marker_token" && "$marker" -ef "$marker_token" ]]; then
        if (( api_stopped )); then
            if systemctl stop "$api_unit" &&
               switch_link "$api_root/current" "$old_api" &&
               switch_link "$site_root/current" "$old_site" &&
               { (( ! config_switched )) || restore_environment; } &&
               systemctl start "$api_unit" && require_schema "$old_schema"; then
                rm -f -- "$marker"
                printf 'Rolled back to schema 008.\n'
            else
                printf 'Rollback requires attention. The maintenance marker is active.\n' >&2
                status=1
            fi
        else
            rm -f -- "$marker"
        fi
    fi
    if [[ -n "$stage_env" ]]; then
        rm -f -- "$stage_env"
    fi
    if [[ -n "$marker_token" ]]; then
        rm -f -- "$marker_token"
    fi
    exit "$status"
}
trap finish EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

rollback_dir=$(mktemp -d /etc/tongyan-pilot/.rollback-011.XXXXXXXX)
install -m 0600 -- "$api_env" "$rollback_dir/api.env"
printf '%s\n' "$old_api" "$old_site" >"$rollback_dir/links"
stage_env=$("${prepare[@]}")
[[ "$stage_env" =~ ^/etc/tongyan-pilot/\.api-011-[a-zA-Z0-9_]+\.env$ ]]
cmp -s -- "$api_env" "$rollback_dir/api.env"

marker_token=$(mktemp "$api_root/.maintenance-011.XXXXXXXX")
ln -T -- "$marker_token" "$marker"
probe=( "$python" "$api/scripts/check_pilot_proxy.py" "$origin" --check-shared-routes )
"${probe[@]}" --maintenance
api_stopped=1
systemctl stop "$api_unit"
backup_start=$(date --iso-8601=ns)
systemctl start "$backup_unit"
test "$(systemctl show "$backup_unit" -p Result --value)" = success
backup=$(find /var/backups/tongyan-pilot -maxdepth 1 -type f -name 'tongyan-*.dump' -newermt "$backup_start" -print -quit)
test -n "$backup"
pg_restore --list "$backup" >/dev/null
test "$(runuser -u postgres -- psql -XAtq -d postgres -c "SELECT count(*) FROM pg_stat_activity WHERE datname='tongyan_pilot'")" = 0

runuser -u postgres -- psql -X -v ON_ERROR_STOP=1 -v database="$database" -d postgres <<'SQL'
CREATE DATABASE :"database" WITH TEMPLATE tongyan_pilot OWNER "tongyan-pilot" ALLOW_CONNECTIONS false;
REVOKE ALL PRIVILEGES ON DATABASE :"database" FROM PUBLIC;
ALTER DATABASE :"database" ALLOW_CONNECTIONS true;
SQL
runuser -u postgres -- psql -X -v ON_ERROR_STOP=1 -d "$database" -c 'CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public'

migration=(systemd-run --quiet --collect --wait --pipe
    --property=User=tongyan-pilot --property=Group=tongyan-pilot
    --property=NoNewPrivileges=yes --property=RuntimeMaxSec=40s
    --property=EnvironmentFile="$stage_env" --property=WorkingDirectory="$api/backend")
"${migration[@]}" "$python" -B -m alembic upgrade head

runuser -u tongyan-pilot -- "$python" -B - "$api/scripts" "$database" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from check_restore import snapshot

before, after = snapshot("tongyan_pilot"), snapshot(sys.argv[2])
source_tables = before.keys() - {"alembic_version"}
assert all(before[table] == after.get(table) for table in source_tables)
print(f"Preserved {len(source_tables)} existing business tables.")
PY

cmp -s -- "$api_env" "$rollback_dir/api.env"
config_switched=1
mv -f -- "$stage_env" "$api_env"
stage_env=
switch_link "$api_root/current" "$api"
systemctl start "$api_unit"
require_schema "$target_schema"
switch_link "$site_root/current" "$site"
"${probe[@]}" --maintenance --site-archive "$archive"
rm -f -- "$marker"
"${probe[@]}" --read-only --expected-schema "$target_schema" --site-archive "$archive"
printf 'Pilot API and frontend are serving schema 011. Previous database and rollback configuration retained.\n'
