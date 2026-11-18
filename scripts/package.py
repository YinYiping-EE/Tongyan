"""Build a clean static release with Python 3 standard library only."""
from pathlib import Path
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit, unquote
import hashlib
import json
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FILES = ['index.html', 'clubs.html', 'library.html', 'styles.css',
         'data.js', 'i18n.js', 'app.js', 'pages.js',
         'assets/tongyan-logo.png', 'assets/smartcar-team.png',
         'assets/projects/plant.webp', 'assets/projects/campus.webp', 'assets/projects/sensor.webp',
         'projects.html', 'profile.html', 'apply.html', 'workspace.html',
         'publish.html', 'team.html', 'work.js', 'store.js', 'work.css']

class Links(HTMLParser):
    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key not in ('src', 'href') or not value:
                continue
            url = urlsplit(value)
            if url.scheme or url.netloc or not url.path:
                continue
            target = (ROOT / unquote(url.path)).resolve()
            if not target.is_relative_to(ROOT) or target.relative_to(ROOT).as_posix() not in FILES:
                raise ValueError(f'Unpackaged local resource: {value}')

def main():
    contents = {name: (ROOT / name).read_bytes() for name in FILES}
    for name in FILES:
        if name.endswith('.html'):
            html = contents[name].decode('utf-8')
            # Refresh cache keys in release HTML without changing source files.
            import re
            for asset in FILES:
                if asset.endswith(('.css', '.js')):
                    digest = hashlib.sha256(contents[asset]).hexdigest()[:12]
                    html = re.sub(re.escape(asset) + r'\?v=[a-z0-9-]+', asset + '?v=' + digest, html)
            Links().feed(html)
            contents[name] = html.encode('utf-8')
    manifest = {'builtAt': datetime.now(timezone.utc).isoformat(),
                'files': {n: hashlib.sha256(v).hexdigest() for n, v in contents.items()}}
    output = ROOT / 'dist'
    output.mkdir(exist_ok=True)
    archive = output / 'tongyan-static.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as package:
        for name, data in contents.items():
            package.writestr('site/' + name, data)
        package.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
        package.write(ROOT / 'deploy/nginx.conf', 'nginx.conf')
        package.write(ROOT / 'deploy/README.md', 'DEPLOY.md')
    print(f'Validated {len(contents)} site files. Release: {archive}')

if __name__ == '__main__':
    main()
