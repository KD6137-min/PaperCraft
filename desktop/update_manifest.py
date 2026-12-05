"""Release verification only. This module never downloads or executes an installer.

The native updater and independent installer helper both use this verifier.
A server-supplied hash/key is never accepted as a trust anchor.
"""
import base64
import hashlib
import json
from pathlib import Path
import re
import time
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PRODUCT = 'PaperCraft.AnswerCard'
DOWNLOAD_ROOT = 'https://47.109.153.33/answer-card/downloads/releases/'
MAX_PACKAGE = 800 * 1024 * 1024


def version(value):
    if not isinstance(value,str) or not re.fullmatch(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)',value):
        raise ValueError('版本号无效')
    return tuple(map(int,value.split('.')))


def verify_manifest(raw, trusted_public_key, current_version, *, now=None, allow_current=False,
                    platform='windows-x64'):
    if not trusted_public_key:raise ValueError('未配置信任公钥，禁止自动安装')
    if not isinstance(raw,bytes) or len(raw)>65536:raise ValueError('更新清单大小无效')
    envelope=json.loads(raw)
    payload=base64.b64decode(envelope['payload'],validate=True)
    signature=base64.b64decode(envelope['signature'],validate=True)
    if len(payload)>32768:raise ValueError('签名内容过大')
    Ed25519PublicKey.from_public_bytes(trusted_public_key).verify(signature,payload)
    data=json.loads(payload)
    if platform not in ('windows-x64', 'macos-arm64'):
        raise ValueError('不支持的更新平台')
    if data['product']!=PRODUCT or data['platform']!=platform or data['channel']!='stable' or type(data['schema']) is not int or data['schema']!=1:
        raise ValueError('更新不适用于当前客户端')
    now=int(time.time()) if now is None else now
    if type(data['issued']) is not int or type(data['expires']) is not int:
        raise ValueError('更新有效期无效')
    if not (data['issued']<=now+300 and now<data['expires']<=data['issued']+90*86400):
        raise ValueError('更新清单尚未生效或已过期')
    candidate=version(data['version']);current=version(current_version)
    if candidate<current or (candidate==current and not allow_current):raise ValueError('拒绝重复安装或自动降级')
    if version(data['minimum_version'])>version(current_version):raise ValueError('需要先手动升级')
    suffix = 'windows-x64.exe' if platform == 'windows-x64' else 'macos-arm64.dmg'
    expected=DOWNLOAD_ROOT+'answer-card-'+data['version']+'-'+suffix
    if data['url']!=expected:raise ValueError('更新地址不受信任')
    if type(data['size']) is not int or not 0<data['size']<=MAX_PACKAGE:raise ValueError('更新包大小无效')
    if not re.fullmatch('[0-9a-f]{64}',data['sha256']):raise ValueError('摘要无效')
    return data


def verify_package(path, verified_manifest):
    path=Path(path)
    if path.stat().st_size!=verified_manifest['size']:raise ValueError('安装包不完整')
    digest=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
    if digest.hexdigest()!=verified_manifest['sha256']:raise ValueError('安装包校验失败')
