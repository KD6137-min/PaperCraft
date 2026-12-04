"""Offline service isolation: no public binding or cross-site access."""
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import json

import pytest
from PySide6.QtCore import QUrl
from desktop.service import LocalService
from desktop.app import is_local_url


def test_local_service_requires_token_host_and_origin():
    service=LocalService(workers=1).start()
    try:
        assert service.server.server_address[0]=='127.0.0.1'
        assert service.server.server_port!=8080
        for headers in ({},{'X-Desktop-Token':'wrong'},
                        {'X-Desktop-Token':service.token,'Origin':'https://untrusted.example'},
                        {'X-Desktop-Token':service.token,'Host':'untrusted.example'}):
            with pytest.raises(HTTPError) as error:
                urlopen(Request(service.origin+'/api/default',headers=headers),timeout=5)
            assert error.value.code==403
        headers={'X-Desktop-Token':service.token,'Origin':service.origin}
        with urlopen(Request(service.origin+'/api/default',headers=headers),timeout=5) as response:
            project=json.load(response)['project']
        assert project['school_name']=='中国民用航空飞行学院答题卡'
        project['student_id']['digits']=16  # Imported legacy project.
        with urlopen(Request(service.origin+'/api/render',data=json.dumps(project).encode(),
                             headers={**headers,'Content-Type':'application/json'}),timeout=45) as response:
            result=json.load(response)
            assert len(result['pages'])==3
            assert result['project']['student_id']['digits']==11
            assert result['pages'][0]['layout']['student_id_region']['digits']==11
        with pytest.raises(HTTPError) as error:
            urlopen(Request(service.origin+'/api/render',data=b'{}',headers={'Content-Type':'application/json'}),timeout=5)
        assert error.value.code==403
    finally:
        service.stop()
    assert not service.thread.is_alive()
    service.stop()  # Repeated application cleanup is safe.


def test_local_navigation_does_not_accept_similar_hosts():
    origin='http://127.0.0.1:45678'
    assert is_local_url(QUrl(origin+'/'),origin)
    for url in ['http://127.0.0.1:80/','http://127.0.0.1.evil.test:45678/','https://127.0.0.1:45678/',
                'file:///C:/Windows/win.ini','http://localhost:45678/','https://example.com']:
        assert not is_local_url(QUrl(url),origin)
