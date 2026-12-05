import json
import uuid
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import pytest
from desktop.drafts import DraftStore
from desktop.service import LocalService


def project(title="课程"):
    return {"course_name": title, "subjective_questions": [], "revision": 2}


def test_order_backup_and_corruption_recovery(tmp_path):
    store = DraftStore(tmp_path)
    document = str(uuid.uuid4())
    store.save(document, 1, project("第一版"))
    store.save(document, 3, project("第三版"))
    assert store.save(document, 2, project("迟到")) == 3
    assert store.read(document)["project"]["course_name"] == "第三版"
    store.path(document).write_text("broken")
    assert store.read(document)["project"]["course_name"] == "第一版"
    assert len(store.list()) == 1


def test_atomic_failure_preserves_current(tmp_path, monkeypatch):
    store = DraftStore(tmp_path); document = str(uuid.uuid4())
    store.save(document, 1, project())
    import desktop.drafts as drafts
    original = drafts.os.replace
    def fail(src, dst):
        if str(dst).endswith(".json"): raise OSError("disk full")
        original(src, dst)
    monkeypatch.setattr(drafts.os, "replace", fail)
    with pytest.raises(OSError): store.save(document, 2, project("新值"))
    assert store.read(document)["sequence"] == 1
    assert not list(tmp_path.glob("*.tmp"))


@pytest.mark.parametrize("document", ["../outside", "x", "a"*36, None])
def test_invalid_paths(tmp_path, document):
    with pytest.raises(ValueError): DraftStore(tmp_path).read(document)


def test_sessions_are_separate(tmp_path):
    a, b = str(uuid.uuid4()), str(uuid.uuid4()); store = DraftStore(tmp_path)
    store.save(a, 10, project("甲")); store.save(b, 1, project("乙"))
    assert len(store.list()) == 2
    assert DraftStore(tmp_path).read(a)["sequence"] == 10


def test_draft_api_security_and_no_render(tmp_path):
    service = LocalService(workers=1, draft_root=tmp_path).start()
    try:
        document = str(uuid.uuid4())
        data = json.dumps(dict(id=document, sequence=1, project=project())).encode()
        with pytest.raises(HTTPError) as error:
            urlopen(Request(service.origin+'/api/local/drafts',data=data),timeout=5)
        assert error.value.code == 403
        headers = {'X-Desktop-Token':service.token,'Content-Type':'application/json'}
        with urlopen(Request(service.origin+'/api/local/drafts',data=data,headers=headers),timeout=5) as response:
            assert json.load(response)['sequence'] == 1
        with urlopen(Request(service.origin+'/api/local/drafts',headers=headers),timeout=5) as response:
            assert len(json.load(response)['drafts']) == 1
        assert not service.server.renderer._processes
    finally: service.stop()


def test_native_recovery_survives_new_port_and_rejects_overwriting_other_session(tmp_path):
    document=str(uuid.uuid4())
    first=LocalService(workers=1,draft_root=tmp_path).start()
    try:
        headers={'X-Desktop-Token':first.token,'Content-Type':'application/json'}
        data=json.dumps(dict(id=document,sequence=1,project=project('跨次启动'))).encode()
        with urlopen(Request(first.origin+'/api/local/drafts',headers=headers,data=data),timeout=5) as response:
            assert response.status==200
    finally:first.stop()
    second=LocalService(workers=1,draft_root=tmp_path).start()
    try:
        headers={'X-Desktop-Token':second.token,'Content-Type':'application/json'}
        with urlopen(Request(second.origin+'/api/local/drafts/'+document,headers=headers),timeout=5) as response:
            assert json.load(response)['project']['course_name']=='跨次启动'
        with pytest.raises(HTTPError) as error:
            urlopen(Request(second.origin+'/api/local/drafts',headers=headers,data=data),timeout=5)
        assert error.value.code==400
    finally:second.stop()
