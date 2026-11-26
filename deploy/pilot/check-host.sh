#!/usr/bin/env bash
# Read-only preflight for the separate Tongyan pilot API on Ubuntu.
set -euo pipefail

check_ai=0
if [[ $# -eq 1 && $1 == --ai ]]; then
    check_ai=1
elif [[ $# -ne 0 ]]; then
    printf 'Usage: bash check-host.sh [--ai]\n' >&2
    exit 2
fi

missing=0
for command in python3 nginx psql pg_dump pg_restore curl; do
    if ! command -v "$command" >/dev/null; then
        printf 'Missing command: %s\n' "$command"
        missing=1
    fi
done

if command -v dpkg-query >/dev/null &&
    ! dpkg-query -W -f='${Status}' python3-venv 2>/dev/null | grep -qx 'install ok installed'; then
    printf 'Missing package: python3-venv\n'
    missing=1
fi

if ! systemctl is-active --quiet nginx; then
    printf 'Nginx is not active.\n'
    missing=1
fi
if ! systemctl is-active --quiet postgresql; then
    printf 'PostgreSQL service is not active.\n'
    missing=1
fi
if ! test -d /etc/nginx/calculator-sites.d; then
    printf 'Existing HTTPS route include directory is missing.\n'
    missing=1
fi
if [[ -n "$(ss -H -ltn 'sport = :8014')" ]] &&
    ! systemctl is-active --quiet tongyan-pilot.service; then
    printf 'Pilot port 8014 is already in use by an unverified service.\n'
    missing=1
fi

if (( check_ai )); then
    if [[ $EUID -ne 0 ]]; then
        printf 'Run --ai as root to read the pilot environment file and use database peer authentication.\n'
        missing=1
    else
        if python3 - <<'PY'
from pathlib import Path
import shlex
import sys

values = []
try:
    for line in Path("/etc/tongyan-pilot/api.env").read_text(encoding="utf-8").splitlines():
        name, equals, value = line.partition("=")
        if equals and name.strip() == "DASHSCOPE_API_KEY":
            values = shlex.split(value)
except (OSError, ValueError):
    sys.exit(1)
sys.exit(0 if len(values) == 1 and values[0].strip() else 1)
PY
        then
            printf 'DashScope API key is configured.\n'
        else
            printf 'Set DASHSCOPE_API_KEY in /etc/tongyan-pilot/api.env before enabling AI.\n'
            missing=1
        fi

        vector_status=$(runuser -u tongyan-pilot -- psql -XAtw --username tongyan-pilot \
            --host /var/run/postgresql --port 5432 --dbname tongyan_pilot \
            --command "SELECT CASE WHEN EXISTS (SELECT 1 FROM pg_extension WHERE extname='vector') THEN 'enabled'
                WHEN EXISTS (SELECT 1 FROM pg_available_extensions WHERE name='vector') THEN 'available'
                ELSE 'unavailable' END") || vector_status=unknown
        case "$vector_status" in
            enabled) printf 'pgvector is enabled in the pilot database.\n' ;;
            available) printf 'Enable the installed pgvector extension in the pilot database.\n'; missing=1 ;;
            unavailable) printf 'Install pgvector for the pilot PostgreSQL version.\n'; missing=1 ;;
            *) printf 'Could not verify pgvector in the pilot database.\n'; missing=1 ;;
        esac
    fi
fi

printf '\nMemory and storage before rollout:\n'
free -m
df -h /
if (( missing > 0 )); then
    exit 2
fi
printf '\nHost prerequisites are present. Validate the HTTPS include before release.\n'
