import base64
import io
import json
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import fitz
import pytest
from PIL import Image
from app.model.project import Project
from desktop.image_assets import ImageAssets, asset_paths, asset_info, MAX_IMAGE_BYTES
from desktop.editor_commands import atomic_project_write
from desktop.drafts import DraftStore
from desktop.service import LocalService
from web.server import parse_project, process_request, MAX_IMAGE


def picture(fmt='PNG',orientation=None):
    image=Image.new('RGB',(120,60),'red');out=io.BytesIO()
    options={}
    if orientation:
        exif=Image.Exif();exif[274]=orientation;options['exif']=exif
    image.save(out,format=fmt,**options);return out.getvalue()


def with_image(data,mime='image/png'):
    project=Project.default().to_dict()
    project['subjective_questions'][5]['stem_image']={'data':data,'mime':mime,'rect':[2,10,60,30]}
    return project


def test_original_bytes_preserved_thumbnail_and_exif_orientation(qapp,tmp_path):
    store=ImageAssets(tmp_path/'images');raw=picture('JPEG',6)
    try:
        info=store.import_stream(io.BytesIO(raw),len(raw))
        assert (info['width'],info['height'])==(60,120)
        original,meta,preview=asset_paths(store.root,info['data'])
        assert original.read_bytes()==raw and preview.exists()
        assert store.import_stream(io.BytesIO(raw),len(raw))==info
        assert len(list(store.root.glob('*.image')))==1
    finally:store.close()


def test_resource_refs_never_cross_web_and_pdf_uses_original(qapp,tmp_path):
    store=ImageAssets(tmp_path/'images');raw=picture();info=store.import_stream(io.BytesIO(raw),len(raw))
    data=with_image(info['data'])
    try:
        assert process_request('/api/render',data)[0]==400
        status,result=process_request('/api/render',data,image_root=store.root)
        assert status==200 and result['project']['subjective_questions'][5]['stem_image']['data']==info['data']
        status,pdf=process_request('/api/pdf',data,True,image_root=store.root)
        assert status==200
        with fitz.open(stream=pdf,filetype='pdf') as doc:
            assert any((im[2],im[3])==(120,60) for page in doc for im in page.get_images())
    finally:store.close()


def test_portable_project_self_contained_and_import_into_fresh_store(qapp,tmp_path):
    first=ImageAssets(tmp_path/'first');second=ImageAssets(tmp_path/'second');raw=picture()
    try:
        info=first.import_stream(io.BytesIO(raw),len(raw));project=with_image(info['data'])
        target=tmp_path/'portable.jypaper';atomic_project_write(target,json.dumps(project),first)
        disk=json.loads(target.read_text(encoding='utf-8'))
        assert base64.b64decode(disk['subjective_questions'][5]['stem_image']['data'])==raw
        assert 'local-image:' not in target.read_text(encoding='utf-8')
        imported=second.read_project(target)
        assert imported['subjective_questions'][5]['stem_image']['data']==info['data']
        assert asset_paths(second.root,info['data'])[0].read_bytes()==raw
    finally:first.close();second.close()


def test_missing_image_cancels_atomic_save_keeps_existing_project(qapp,tmp_path):
    store=ImageAssets(tmp_path/'images');target=tmp_path/'kept.jypaper';target.write_bytes(b'keep')
    try:
        with pytest.raises(OSError):atomic_project_write(target,json.dumps(with_image('local-image:'+'a'*64)),store)
        assert target.read_bytes()==b'keep'
    finally:store.close()


@pytest.mark.parametrize('reference',['local-image:../../private','local-image:'+'x'*64,'file:///secret'])
def test_no_arbitrary_asset_paths(tmp_path,reference):
    with pytest.raises(ValueError):asset_paths(tmp_path,reference)


def test_invalid_image_limits_and_external_refs(qapp,tmp_path):
    store=ImageAssets(tmp_path/'images')
    try:
        with pytest.raises(ValueError):store.import_stream(io.BytesIO(b'bad'),3)
        with pytest.raises(ValueError):store.import_stream(io.BytesIO(),MAX_IMAGE_BYTES+1)
        with pytest.raises(ValueError):store.import_stream(io.BytesIO(b'a'),2)
        with pytest.raises(ValueError):store.internalize(with_image('local-image:'+'a'*64))
        assert not list(store.root.glob('*.tmp'))
    finally:store.close()


def test_web_ten_megabyte_boundary(qapp):
    assert MAX_IMAGE==10*1024*1024
    raw=picture();accepted=raw+b'\0'*(MAX_IMAGE-len(raw))
    parse_project(with_image(base64.b64encode(accepted).decode('ascii')))
    with pytest.raises(ValueError,match='10 MB'):
        parse_project(with_image(base64.b64encode(accepted+b'0').decode('ascii')))


def test_gc_preserves_drafts_previous_and_other_running_window(qapp,tmp_path):
    root=tmp_path/'drafts';drafts=DraftStore(root)
    first=ImageAssets(root/'images');second=ImageAssets(root/'images');raw=picture()
    info=first.import_stream(io.BytesIO(raw),len(raw))
    first.close(root)
    assert asset_paths(second.root,info['data'])[0].exists()
    drafts.save('a'*36,1,with_image(info['data']))
    drafts.save('a'*36,2,Project.default().to_dict())
    second.close(root)
    assert asset_paths(root/'images',info['data'])[0].exists()  # Previous revision still references it.
    drafts.save('a'*36,3,Project.default().to_dict())
    third=ImageAssets(root/'images');third.close(root)
    assert not asset_paths(root/'images',info['data'])[0].exists()


def test_native_image_http_is_authenticated_and_draft_survives_restart(qapp,tmp_path):
    service=LocalService(workers=1,draft_root=tmp_path/'drafts').start();raw=picture()
    try:
        headers={'X-Desktop-Token':service.token,'Content-Type':'application/octet-stream'}
        with pytest.raises(HTTPError) as error:urlopen(Request(service.origin+'/api/local/images',data=raw))
        assert error.value.code==403
        with urlopen(Request(service.origin+'/api/local/images',data=raw,headers=headers)) as response:info=json.load(response)
        with urlopen(Request(service.origin+'/api/local/images/'+info['data'][12:],headers=headers)) as response:assert response.read().startswith(b'\x89PNG')
        document='b'*36;project=with_image(info['data'])
        body=json.dumps(dict(id=document,sequence=1,project=project)).encode()
        with urlopen(Request(service.origin+'/api/local/drafts',data=body,headers=headers)) as response:assert response.status==200
    finally:service.stop()
    other=LocalService(workers=1,draft_root=tmp_path/'drafts').start()
    try:
        with urlopen(Request(other.origin+'/api/local/drafts/'+document,headers={'X-Desktop-Token':other.token})) as response:
            assert json.load(response)['project']['subjective_questions'][5]['stem_image']['data']==info['data']
        assert asset_paths(other.assets.root,info['data'])[0].read_bytes()==raw
    finally:other.stop()


def test_pixel_bomb_rejected_before_decode(qapp,tmp_path):
    import struct,zlib
    raw=bytearray(picture());raw[16:24]=struct.pack('>II',9000,9000)
    raw[29:33]=struct.pack('>I',zlib.crc32(raw[12:29]))
    store=ImageAssets(tmp_path/'images')
    try:
        with pytest.raises(ValueError,match='6400'):store.import_stream(io.BytesIO(raw),len(raw))
        assert not list(store.root.glob('*.tmp'))
    finally:store.close()


def test_portable_size_limit_preserves_existing_file(qapp,tmp_path,monkeypatch):
    import desktop.image_assets as module
    store=ImageAssets(tmp_path/'images');raw=picture();info=store.import_stream(io.BytesIO(raw),len(raw))
    target=tmp_path/'existing.jypaper';target.write_bytes(b'keep')
    monkeypatch.setattr(module,'MAX_PROJECT_BYTES',100)
    try:
        with pytest.raises(ValueError,match='512'):atomic_project_write(target,json.dumps(with_image(info['data'])),store)
        assert target.read_bytes()==b'keep'
    finally:store.close()
