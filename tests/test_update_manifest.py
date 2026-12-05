import base64
import hashlib
import json
import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from desktop.update_manifest import PRODUCT, DOWNLOAD_ROOT, verify_manifest, verify_package


def manifest():
    return dict(schema=1,product=PRODUCT,platform='windows-x64',channel='stable',version='1.1.0',minimum_version='1.0.0',
                issued=1000,expires=2000,url=DOWNLOAD_ROOT+'answer-card-1.1.0-windows-x64.exe',size=4,sha256=hashlib.sha256(b'test').hexdigest())


def signed(data, key):
    payload=json.dumps(data).encode()
    return json.dumps(dict(payload=base64.b64encode(payload).decode(),signature=base64.b64encode(key.sign(payload)).decode())).encode()


def test_valid_signature_and_package(tmp_path):
    key=Ed25519PrivateKey.generate()
    data=verify_manifest(signed(manifest(),key),key.public_key().public_bytes_raw(),'1.0.0',now=1500)
    package=tmp_path/'package.bin';package.write_bytes(b'test');verify_package(package,data)
    package.write_bytes(b'evil')
    with pytest.raises(ValueError):verify_package(package,data)


def test_server_cannot_supply_its_own_trust_key():
    trusted=Ed25519PrivateKey.generate();attacker=Ed25519PrivateKey.generate()
    with pytest.raises(InvalidSignature):verify_manifest(signed(manifest(),attacker),trusted.public_key().public_bytes_raw(),'1.0.0',now=1500)
    with pytest.raises(ValueError):verify_manifest(signed(manifest(),trusted),b'','1.0.0',now=1500)


@pytest.mark.parametrize('changes',[
    {'version':'0.9.0'}, {'version':'1.0.0'}, {'version':'01.2.3'}, {'version':'1.1.0-beta'},
    {'minimum_version':'2.0.0'}, {'url':'http://untrusted.test/setup'}, {'url':DOWNLOAD_ROOT+'../setup.exe'},
    {'expires':1499}, {'issued':1801}, {'expires':999999999}, {'platform':'linux'}, {'channel':'beta'},
    {'product':'other'}, {'schema':2}, {'size':-1}, {'size':True}, {'size':900*1024*1024}, {'sha256':'invalid'}])
def test_signed_but_inapplicable_manifest_is_rejected(changes):
    data={**manifest(),**changes};key=Ed25519PrivateKey.generate()
    with pytest.raises(ValueError):verify_manifest(signed(data,key),key.public_key().public_bytes_raw(),'1.0.0',now=1500)


def test_current_release_can_be_checked_but_not_installed_again():
    data=manifest();key=Ed25519PrivateKey.generate();raw=signed(data,key)
    assert verify_manifest(raw,key.public_key().public_bytes_raw(),'1.1.0',now=1500,allow_current=True)['version']=='1.1.0'
    with pytest.raises(ValueError):verify_manifest(raw,key.public_key().public_bytes_raw(),'1.1.0',now=1500)


def test_macos_manifest_is_separate_from_windows_and_hash_checked(tmp_path):
    key=Ed25519PrivateKey.generate()
    data={**manifest(), 'platform':'macos-arm64',
          'url':DOWNLOAD_ROOT+'answer-card-1.1.0-macos-arm64.dmg'}
    raw=signed(data,key)
    with pytest.raises(ValueError):
        verify_manifest(raw,key.public_key().public_bytes_raw(),'1.0.0',now=1500)
    verified=verify_manifest(raw,key.public_key().public_bytes_raw(),'1.0.0',now=1500,
                             platform='macos-arm64')
    package=tmp_path/'ready.dmg';package.write_bytes(b'test')
    verify_package(package,verified)
    for change in ({'url':DOWNLOAD_ROOT+'answer-card-1.1.0-windows-x64.exe'},
                   {'platform':'windows-x64'}, {'url':'https://evil.test/update.dmg'}):
        with pytest.raises(ValueError):
            verify_manifest(signed({**data,**change},key),key.public_key().public_bytes_raw(),
                            '1.0.0',now=1500,platform='macos-arm64')
