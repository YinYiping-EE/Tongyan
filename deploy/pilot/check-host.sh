#!/usr/bin/env bash
# Read-only preflight for the separate Tongyan pilot API on Ubuntu.
set -euo pipefail

missing=0
for command in python3 nginx psql pg_dump pg_restore unzip htpasswd curl; do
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

printf '\nMemory and storage before rollout:\n'
free -m
df -h /
if (( missing > 0 )); then
    exit 2
fi
printf '\nHost prerequisites are present. Validate the HTTPS include and pilot credentials before release.\n'
