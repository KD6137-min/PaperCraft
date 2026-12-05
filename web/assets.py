"""One content-addressed bundle keeps relative ES module imports consistent."""
import hashlib
import json
from pathlib import Path
from app import APP_VERSION

ASSET_ROOT = Path(__file__).resolve().parent / 'static'
ASSET_NAMES = ('app.js', 'api-path.js', 'drafts.js', 'updates.js', 'editor-core.js',
               'tiled-editor.js', 'fill-editor.js', 'history.js', 'browser-toolbar.js', 'toolbar.css', 'onboarding.js', 'onboarding.css', 'style.css', 'favicon.svg')
API_PROTOCOL = 1


def bundle_id(root=ASSET_ROOT):
    digest=hashlib.sha256()
    for name in ('index.html', *ASSET_NAMES):
        digest.update(name.encode('ascii')+b'\0'+(root/name).read_bytes()+b'\0')
    return digest.hexdigest()[:24]


def index_html(root=ASSET_ROOT):
    text=(root/'index.html').read_text(encoding='utf-8')
    identity=bundle_id(root)
    for name in ASSET_NAMES:
        text=text.replace('./'+name, './assets/'+identity+'/'+name)
    return text.encode('utf-8')


def version_info(root=ASSET_ROOT):
    return {'version':APP_VERSION, 'bundle':bundle_id(root), 'api_protocol':API_PROTOCOL}


def stage_public(target, root=ASSET_ROOT):
    """Write only a staging directory, never replace the live gateway's files."""
    target=Path(target);identity=bundle_id(root)
    assets=target/'assets'/identity;assets.mkdir(parents=True,exist_ok=True)
    for name in ASSET_NAMES:
        data=(root/name).read_bytes();path=assets/name
        if path.exists() and path.read_bytes()!=data:raise ValueError('不可覆盖已发布的静态资源')
        path.write_bytes(data)
    (target/'index.html').write_bytes(index_html(root))
    (target/'version.json').write_text(json.dumps(version_info(root)), encoding='utf-8')
    return identity
