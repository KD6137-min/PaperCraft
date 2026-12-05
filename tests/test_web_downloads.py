from contextlib import contextmanager
from threading import Thread
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import pytest
from web.server import create_server
from web.downloads import installer_path


@contextmanager
def serving(package=None):
    server=create_server('127.0.0.1',0,app_installer=package)
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    try:yield f'http://127.0.0.1:{server.server_port}'
    finally:
        server.shutdown();server.server_close();server.renderer.shutdown(wait=True);thread.join()


def test_only_configured_installer_is_served_as_a_non_cached_attachment(tmp_path):
    package=tmp_path/'latest.exe';payload=b'MZ'+bytes(range(256))*2200;package.write_bytes(payload)
    with serving(package) as base:
        url=base+'/downloads/answer-card-windows.exe'
        with urlopen(Request(url,method='HEAD')) as result:
            assert int(result.headers['Content-Length'])==len(payload)
            assert 'attachment' in result.headers['Content-Disposition']
            assert "filename*=UTF-8''" in result.headers['Content-Disposition']
            assert result.headers['Cache-Control']=='no-store'
            assert result.read()==b''
        with urlopen(url) as result:assert result.read()==payload
        with pytest.raises(HTTPError) as error:urlopen(base+'/downloads/latest.exe')
        assert error.value.code==404
        package.unlink()
        with pytest.raises(HTTPError) as error:urlopen(url)
        assert error.value.code==503


def test_no_default_exposure_or_external_download_redirect():
    with serving() as base:
        with pytest.raises(HTTPError) as error:urlopen(base+'/downloads/answer-card-windows.exe')
        assert error.value.code==503


def test_invalid_package_configuration_fails_before_binding(tmp_path):
    text=tmp_path/'secret.txt';text.write_text('private')
    with pytest.raises(ValueError):installer_path(text)
    with pytest.raises(FileNotFoundError):installer_path(tmp_path/'missing.exe')
