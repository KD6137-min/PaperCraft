"""Offline Ed25519 signing. The private key stays DPAPI-encrypted outside the repo."""
import argparse
import base64
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import time
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from desktop.update_manifest import PRODUCT, DOWNLOAD_ROOT, version

ROOT=Path(__file__).resolve().parents[1]


def dpapi(data, *, decrypt=False):
    class Blob(ctypes.Structure):
        _fields_=[('size',wintypes.DWORD),('data',ctypes.POINTER(ctypes.c_ubyte))]
    buf=(ctypes.c_ubyte*len(data)).from_buffer_copy(data)
    source=Blob(len(data),buf);target=Blob()
    dll=ctypes.WinDLL('crypt32',use_last_error=True)
    func=dll.CryptUnprotectData if decrypt else dll.CryptProtectData
    func.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
    func.restype=wintypes.BOOL
    if not func(ctypes.byref(source),None,None,None,None,1,ctypes.byref(target)):raise ctypes.WinError(ctypes.get_last_error())
    kernel=ctypes.WinDLL('kernel32');kernel.LocalFree.argtypes=[ctypes.c_void_p]
    try:return ctypes.string_at(target.data,target.size)
    finally:kernel.LocalFree(target.data)


def key_path():
    return Path(os.environ['LOCALAPPDATA'])/'PaperCraftRelease'/'signing-key.dpapi'


def private_key(path=None):
    secret=os.environ.get('PAPER_RELEASE_SIGNING_KEY')
    if secret and path is None:
        return Ed25519PrivateKey.from_private_bytes(base64.b64decode(secret,validate=True))
    path=(path or key_path()).resolve()
    if path.is_relative_to(ROOT):raise ValueError('发行私钥必须位于仓库之外')
    return Ed25519PrivateKey.from_private_bytes(dpapi(path.read_bytes(),decrypt=True))


def envelope(payload, key):
    raw=json.dumps(payload,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode('utf-8')
    return json.dumps({'payload':base64.b64encode(raw).decode(),'signature':base64.b64encode(key.sign(raw)).decode()},indent=2).encode()


def sign_package(package, release_version, minimum='1.0.0', *, path=None, now=None,
                 platform='windows-x64'):
    from desktop.release_key import PUBLIC_KEY
    version(release_version);version(minimum)
    key=private_key(path)
    if key.public_key().public_bytes_raw()!=PUBLIC_KEY:raise ValueError('发行私钥与内置公钥不匹配')
    package=Path(package);stamp=int(time.time()) if now is None else now
    digest=hashlib.sha256()
    with package.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
    if platform not in ('windows-x64', 'macos-arm64'):
        raise ValueError('不支持的发行平台')
    suffix = 'windows-x64.exe' if platform == 'windows-x64' else 'macos-arm64.dmg'
    expected = 'answer-card-' + release_version + '-' + suffix
    if package.name != expected:
        raise ValueError('发行包文件名应为 ' + expected)
    payload=dict(schema=1,product=PRODUCT,platform=platform,channel='stable',version=release_version,
                 minimum_version=minimum,issued=stamp,expires=stamp+60*86400,size=package.stat().st_size,
                 sha256=digest.hexdigest(),url=DOWNLOAD_ROOT+expected)
    return envelope(payload,key)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='action',required=True)
    sub.add_parser('init')
    sign=sub.add_parser('sign');sign.add_argument('package',type=Path);sign.add_argument('--version',required=True)
    sign.add_argument('--minimum',default='1.0.0');sign.add_argument('--output',required=True,type=Path)
    sign.add_argument('--platform',choices=('windows-x64','macos-arm64'),default='windows-x64')
    args=parser.parse_args()
    if args.action=='init':
        path=key_path();path.parent.mkdir(parents=True,exist_ok=True)
        if not path.exists():
            key=Ed25519PrivateKey.generate()
            with path.open('xb') as stream:stream.write(dpapi(key.private_bytes_raw()))
        key=private_key();public=base64.b64encode(key.public_key().public_bytes_raw()).decode()
        target=ROOT/'desktop/release_key.py'
        content='"""Public verification key only. Private signing material is never distributed."""\nimport base64\nPUBLIC_KEY = base64.b64decode('+repr(public)+')\n'
        if target.exists() and target.read_text(encoding='utf-8')!=content:raise ValueError('拒绝悄悄更换已固定的发行公钥')
        target.write_text(content,encoding='utf-8');print('Public key pinned; encrypted private key:',path)
    else:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_bytes(sign_package(args.package,args.version,args.minimum,platform=args.platform));print(args.output)


if __name__=='__main__':main()
