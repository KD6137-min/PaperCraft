import json
from pathlib import Path
import pytest
from web.assets import ASSET_NAMES, bundle_id, index_html, stage_public
from deploy.switch_cloud_release import switch, wait_for_drain
from deploy.install_cloud_route import release_location


def test_content_addressed_assets(tmp_path):
    identity=stage_public(tmp_path)
    assert len(identity)==24
    assert ('./assets/'+identity+'/app.js').encode() in index_html()
    assert all((tmp_path/'assets'/identity/name).is_file() for name in ASSET_NAMES)
    assert json.loads((tmp_path/'version.json').read_text())['bundle']==bundle_id()
    (tmp_path/'assets'/identity/'app.js').write_text('tampered')
    with pytest.raises(ValueError):stage_public(tmp_path)


def test_drain_timeout_never_forces_stop():
    ticks=iter([0,0,2])
    assert not wait_for_drain('gateway',{'10'},timeout=1,run=lambda a:'10 nginx: worker process',clock=lambda:next(ticks),sleep=lambda _:None)
    assert wait_for_drain('gateway',{'10'},run=lambda a:'20 nginx: worker process')
    with pytest.raises(ValueError):wait_for_drain('gateway',set())


@pytest.mark.parametrize('drained',[False,True])
def test_switch_orders_health_then_reload_then_drain_then_stop(drained):
    calls=[]
    def run(args):
        calls.append(args)
        if args[:2]==['docker','inspect']:
            return json.dumps([{'Id':args[2], 'Config':{'Labels':{'com.docker.compose.service':'paperdesign','com.docker.compose.project':'papercraft-test'}},'State':{'Running':True},'NetworkSettings':{'Networks':{'gateway':{'Aliases':['papercraft-next' if args[2]=='new' else 'papercraft-old']}}}}])
        if 'ps' in args:return '10 nginx: worker process'
        return 'ok'
    def drain(*args,**kwargs):
        assert '--backend' in calls[-1]
        return drained
    assert switch('new','papercraft-next:8080','old','gateway','config','backups',run=run,drain=drain)==drained
    stops=[c for c in calls if c[:2]==['docker','stop']]
    assert bool(stops)==drained
    assert 'python' in calls[2]  # Renderer warmup before routing.


def test_unrelated_container_is_never_changed():
    calls=[]
    def run(args):
        calls.append(args);return json.dumps([{'Config':{'Labels':{}},'State':{'Running':True}}])
    with pytest.raises(ValueError):switch('educationapp','papercraft-next:8080','old','gateway','config','backup',run=run)
    assert len(calls)==1


def test_static_routes_are_opt_in_and_do_not_poll_renderer():
    source=(Path(__file__).resolve().parents[1]/'deploy/nginx-cloud-location.conf').read_text()
    text=release_location(source,'papercraft-next:8080',True)
    assert 'papercraft-next:8080' in text
    assert 'alias /srv/downloads/papercraft-web/version.json' in text
    assert 'location ^~ /answer-card/assets/' in text
    assert release_location(source)==source
    with pytest.raises(ValueError):release_location(source,'other-app:80',True)



def test_static_home_rewrites_directory_uri_before_file_alias():
    source=(Path(__file__).resolve().parents[1]/'deploy/nginx-cloud-location.conf').read_text()
    text=release_location(source,'papercraft-next:8080',True)
    directory=text.split('location = /answer-card/ {',1)[1].split('}',1)[0]
    assert 'rewrite ^ /answer-card/index.html last;' in directory
    assert 'alias' not in directory
    entry=text.split('location = /answer-card/index.html {',1)[1].split('}',1)[0]
    assert 'alias /srv/downloads/papercraft-web/index.html;' in entry
    assert 'return 308' not in entry
    assert 'no-cache' in entry and 'Content-Security-Policy' in entry
