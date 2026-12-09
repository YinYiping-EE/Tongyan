"""Publish the static demo through the configured SSH alias."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import subprocess
import sys
import package

ROOT = Path(__file__).resolve().parents[1]
def run(args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)

def main():
    package.main()
    version = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    archive = ROOT / 'dist/tongyan-static.zip'
    remote = f'/root/tongyan-{version}.zip'
    run(['scp', '-o', 'BatchMode=yes', str(archive), 'aliyun-ubuntu:'+remote])
    result = run(['ssh','-o','BatchMode=yes','aliyun-ubuntu','sha256sum '+remote], capture_output=True, text=True)
    if result.stdout.split()[0] != hashlib.sha256(archive.read_bytes()).hexdigest():
        raise RuntimeError('Archive checksum mismatch')
    script = r'''set -euo pipefail
version=VERSION
app=/opt/websites/tongyan
release="$app/releases/$version"
main=/etc/nginx/sites-available/calculator
route=/etc/nginx/calculator-sites.d/tongyan.conf
test ! -e "$release"
mkdir -p "$release/backup" /etc/nginx/calculator-sites.d
cp -p "$main" "$release/backup/calculator"
if test -f "$route"; then cp -p "$route" "$release/backup/tongyan.conf"; fi
previous=''
if test -L "$app/current"; then previous=$(readlink -f "$app/current"); fi
printf '%s\n' "$previous" > "$release/previous.txt"
rollback() {
  trap - ERR
  cp -p "$release/backup/calculator" "$main"
  if test -f "$release/backup/tongyan.conf"; then cp -p "$release/backup/tongyan.conf" "$route"; else rm -f "$route"; fi
  if test -n "$previous"; then ln -sfn "$previous" "$app/.rollback"; mv -Tf "$app/.rollback" "$app/current"; else rm -f "$app/current"; fi
  nginx -t && systemctl reload nginx
  echo "Deployment failed; restored previous configuration" >&2
  exit 1
}
trap rollback ERR
python3 - "$release" "/root/tongyan-$version.zip" <<'PY'
import sys,zipfile,pathlib
r=pathlib.Path(sys.argv[1])
with zipfile.ZipFile(sys.argv[2]) as z:
    z.extractall(r/'package')
(r/'public').mkdir()
(r/'package/site').rename(r/'public/tongyan')
p=pathlib.Path('/etc/nginx/sites-available/calculator')
s=p.read_text()
inc='    include /etc/nginx/calculator-sites.d/*.conf;'
if inc not in s:
    marker='    location ~ /\\. { deny all; }'
    if s.count(marker)!=1: raise RuntimeError('Cannot safely identify HTTPS insertion point')
    p.write_text(s.replace(marker,inc+'\n'+marker))
PY
chown -R root:root "$release"
chmod -R u=rwX,go=rX "$release"
cp "$release/package/nginx.conf" "$route"
ln -s "$release" "$app/.current-$version"
mv -Tf "$app/.current-$version" "$app/current"
nginx -t
systemctl reload nginx
for path in /tongyan/ /tongyan/clubs.html /tongyan/library.html /tongyan/projects.html /tongyan/profile.html /tongyan/apply.html /tongyan/workspace.html /tongyan/publish.html /tongyan/team.html / /scriptchisel/ /api/health; do
  curl --retry 2 --fail --silent --show-error "https://47.117.170.115$path" -o /dev/null
done
test "$(curl --silent --output /dev/null --write-out '%{http_code}' https://47.117.170.115/tongyan/missing.js)" = 404
trap - ERR
echo "DEPLOYED=$release"
echo "PREVIOUS=$previous"
'''.replace('VERSION',version)
    run(['ssh','-o','BatchMode=yes','aliyun-ubuntu','bash -s'], input=script.encode('utf-8'))
    print('Live: https://47.117.170.115/tongyan/')

if __name__ == '__main__':
    main()
