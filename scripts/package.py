"""Build the static prototype, with an optional compiled catalog client."""
import argparse
from pathlib import Path
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit, unquote
import hashlib
import json
import re
import subprocess
from tempfile import TemporaryDirectory
import zipfile
from package_api import git_source

ROOT = Path(__file__).resolve().parents[1]
FILES = ['index.html', 'clubs.html', 'library.html', 'styles.css',
         'data.js', 'i18n.js', 'app.js', 'pages.js',
         'assets/tongyan-logo.png', 'assets/smartcar-team.png',
         'assets/projects/plant.webp', 'assets/projects/campus.webp', 'assets/projects/sensor.webp',
         'projects.html', 'profile.html', 'apply.html', 'workspace.html',
         'publish.html', 'team.html', 'work.js', 'store.js', 'work.css']

class Links(HTMLParser):
    def __init__(self, files):
        super().__init__()
        self.files = files

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key not in ('src', 'href') or not value:
                continue
            url = urlsplit(value)
            if url.scheme or url.netloc or not url.path:
                continue
            target = (ROOT / unquote(url.path)).resolve()
            if not target.is_relative_to(ROOT) or target.relative_to(ROOT).as_posix() not in self.files:
                raise ValueError(f'Unpackaged local resource: {value}')

def add_live_catalog(contents, compiler):
    for cover in sorted((ROOT / 'assets/projects/covers').glob('*.webp')):
        contents[cover.relative_to(ROOT).as_posix()] = cover.read_bytes()
    source = ROOT / 'integration/tongyan-client'
    with TemporaryDirectory() as staging:
        subprocess.run(['node', str(compiler), '-p', str(source / 'tsconfig.json'),
                        '--outDir', staging], check=True)
        contents['catalog-client.js'] = (Path(staging) / 'client.js').read_bytes()
    pages = {
        'index.html': 'live-home.js',
        'projects.html': 'catalog.js',
        'workspace.html': 'live-workspace.js',
        'profile.html': 'live-workspace.js',
        'publish.html': 'live-publish.js',
        'apply.html': 'live-apply.js',
        'team.html': 'live-team.js',
        'clubs.html': 'live-content.js',
        'library.html': 'live-content.js',
        'feedback.html': 'live-feedback.js',
        'manage.html': 'live-manage.js',
        'match.html': 'live-match.js',
        'guide.html': 'live-guide.js',
        'admin.html': 'live-admin.js',
    }
    for asset in ('competitions.html', 'competition.html', 'competitions.css'):
        contents[asset] = (ROOT / asset).read_bytes()
    data_file = 'competitions-data.json'
    contents[data_file] = (ROOT / 'integration/live-catalog' / data_file).read_bytes()
    modules = ('live-ui.js', 'skill-fit.js', 'skill-tags.js', 'availability.js', 'team-collaboration.js', 'team-coverage.js', 'article-desk.js', 'guide-content.js', 'project-outline.js', 'admin-editors.js', 'project-covers.js', 'role-comparison.js',
               *dict.fromkeys(pages.values()), 'competitions.js')
    imports = {asset: hashlib.sha256(contents[asset]).hexdigest()[:12]
               for asset in ('catalog-client.js', data_file)}
    for module in modules:
        data = (ROOT / 'integration/live-catalog' / module).read_bytes()
        for dependency, digest in imports.items():
            path = f'./{dependency}'
            data = data.replace(f"'{path}'".encode(), f"'{path}?v={digest}'".encode())
        contents[module] = data
        imports[module] = hashlib.sha256(data).hexdigest()[:12]
    for page in ('feedback', 'manage', 'match', 'guide', 'admin'):
        contents[page + '.html'] = contents['workspace.html'].replace(
            b'data-page="workspace"', f'data-page="{page}"'.encode())
    for page in ('guide.html', 'admin.html'):
        contents[page] = contents[page].replace(b' aria-current="page"', b'')
    contents['admin.html'] = contents['admin.html'].replace(
        b'<title>', b'<meta name="robots" content="noindex"><title>').replace(
        '我的工作台 · 同研 Tongyan'.encode(), '管理员面板 · 同研 Tongyan'.encode())
    for page, module in pages.items():
        html = switch_to_live_module(contents[page], page, module)
        contents[page] = insert_competitions_nav(html)


def insert_competitions_nav(html):
    anchor = '<a href="./library.html" data-nav="library">经验库</a>'.encode('utf-8')
    if html.count(anchor) != 1:
        raise ValueError('Could not identify the library entry in the main navigation.')
    return html.replace(anchor, anchor + '<a href="./competitions.html" data-nav="competitions">竞赛</a>'.encode('utf-8'))


def switch_to_live_module(content, page, module):
    html = content.decode('utf-8')
    if page == 'index.html':
        html = live_home_markup(html)
        return html.replace('</head>', f'<script type="module" src="./{module}?v=live"></script></head>').encode('utf-8')
    directory = page in {'clubs.html', 'library.html'}
    html, count = re.subn(r'<script defer src="\./(?:data|store|work|pages)\.js\?v=[a-z0-9-]+"></script>', '', html)
    if count != (2 if directory else 3) or html.count('</head>') != 1:
        raise ValueError(f'Could not identify the original script tags in {page}.')
    if directory:
        partner = re.search(r'<section id="smartcar"(?=[\s>]).*?</section>', html, flags=re.DOTALL) if page == 'clubs.html' else None
        if page == 'clubs.html' and partner is None:
            raise ValueError('Could not identify the partner section in clubs.html.')
        body = '<div id="work-root"></div>' + (partner.group() if partner else '')
        html, count = re.subn(r'(<main\b[^>]*>).*?(</main>)', lambda match: match[1] + body + match[2],
                              html, flags=re.DOTALL)
        if count != 1:
            raise ValueError(f'Could not identify the directory body in {page}.')
    html = html.replace('</head>', f'<script type="module" src="./{module}?v=live"></script></head>')
    html = html.replace('<span class="footer-demo">交互原型 · 示例数据</span>', '')
    return html.encode('utf-8')


def live_home_markup(html):
    replacements = (
        ('<body>', '<body data-live-home>'),
        ('<span class="status-dot"></span><span class="prototype-label">交互原型</span>',
         '<div id="home-ai-account" class="home-ai-account" hidden></div>'),
        ('<span class="count-badge" id="project-count">3 个示例项目</span>',
         '<span class="count-badge" id="project-count" hidden></span>'),
        ('<a class="text-button" href="./projects.html">浏览项目库<span data-icon="arrow-right"></span></a>',
         '<div class="home-project-actions"><button type="button" class="text-button" id="home-next-projects" '
         'aria-controls="project-grid" hidden>换一批<span data-icon="rotate"></span></button>'
         '<a class="text-button" href="./projects.html">浏览项目库<span data-icon="arrow-right"></span></a></div>'),
        ('<div class="project-grid" id="project-grid"></div>',
         '<p id="home-project-update" class="sr-only" role="status"></p><div class="project-grid" id="project-grid"></div>'),
        ('<span class="footer-demo">交互原型 · 示例数据</span>', ''),
    )
    for original, replacement in replacements:
        if html.count(original) != 1:
            raise ValueError(f'Could not find the homepage element: {original}')
        html = html.replace(original, replacement)
    html, club = re.subn(r'<a class="club-preview" href="\./clubs\.html#ai">.*?</a>',
                        '<div id="live-home-clubs"></div>', html, flags=re.DOTALL)
    html, article = re.subn(r'<article class="article-preview">.*?</article>',
                           '<div id="live-home-articles"></div>', html, flags=re.DOTALL)
    if club != 1 or article != 1:
        raise ValueError('Could not identify the homepage directory previews.')
    return html


def main(live_catalog=False, compiler=None, *, output=None):
    contents = {name: (ROOT / name).read_bytes() for name in FILES}
    if live_catalog:
        add_live_catalog(contents, compiler or ROOT / 'frontend/node_modules/typescript/bin/tsc')
    for name in contents:
        if name.endswith('.html'):
            html = contents[name].decode('utf-8')
            # Refresh cache keys in release HTML without changing source files.
            for asset in contents:
                if asset.endswith(('.css', '.js')):
                    digest = hashlib.sha256(contents[asset]).hexdigest()[:12]
                    html = re.sub(re.escape(asset) + r'\?v=[a-z0-9-]+', asset + '?v=' + digest, html)
            Links(contents).feed(html)
            contents[name] = html.encode('utf-8')
    manifest = {'builtAt': datetime.now(timezone.utc).isoformat(),
                'files': {n: hashlib.sha256(v).hexdigest() for n, v in contents.items()}}
    if live_catalog:
        manifest.update(kind='live-catalog', source=git_source())
    output = output if output is not None else ROOT / 'dist'
    output.mkdir(exist_ok=True)
    archive_name = 'tongyan-live-catalog.zip' if live_catalog else 'tongyan-static.zip'
    archive = output / archive_name
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as package:
        for name, data in contents.items():
            package.writestr('site/' + name, data)
        package.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
        nginx = 'deploy/pilot/nginx-api.conf' if live_catalog else 'deploy/nginx.conf'
        package.write(ROOT / nginx, 'nginx.conf')
        package.write(ROOT / 'deploy/README.md', 'DEPLOY.md')
    print(f'Validated {len(contents)} site files. Release: {archive}', flush=True)
    return archive

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live-catalog', action='store_true', help='Build a separate server-backed catalog release')
    parser.add_argument('--tsc', type=Path, help='Path to the TypeScript compiler for the live catalog')
    args = parser.parse_args()
    main(args.live_catalog, args.tsc)
