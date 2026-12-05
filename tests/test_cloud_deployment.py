from pathlib import Path
import pytest
from deploy.install_cloud_route import patch_config

ROOT = Path(__file__).resolve().parents[1]


def test_cloud_route_is_idempotent_and_preserves_existing_locations():
    old = "server {\n    resolver 127.0.0.11 valid=1s ipv6=off;\n    location = /developer { return 404; }\n    location /api/ { proxy_pass http://old; }\n}\n"
    zones = (ROOT / "deploy/nginx-cloud-zones.conf").read_text()
    location = (ROOT / "deploy/nginx-cloud-location.conf").read_text()
    result = patch_config(old, zones, location)
    assert "    location /api/ { proxy_pass http://old; }" in result
    assert result.count("location ^~ /answer-card/api/") == 1
    assert patch_config(result, zones, location) == result
    with pytest.raises(ValueError):
        patch_config("server { }", zones, location)


@pytest.mark.parametrize("reject_candidate", [False, True])
def test_gateway_install_keeps_inode_and_restores_rejected_config(tmp_path, monkeypatch, reject_candidate):
    import subprocess
    import sys
    import deploy.install_cloud_route as installer
    target = tmp_path / "gateway.conf"
    original = b"server {\n    resolver 127.0.0.11 valid=1s ipv6=off;\n    location = /developer { return 404; }\n}\n"
    target.write_bytes(original)
    inode = target.stat().st_ino
    backups = tmp_path / "backups"
    calls = []
    def command(args, check):
        calls.append(args)
        if len(calls) == 1:
            assert b"/answer-card/" in target.read_bytes()
            if reject_candidate:
                raise subprocess.CalledProcessError(1, args)
    monkeypatch.setattr(installer.subprocess, "run", command)
    monkeypatch.setattr(sys, "argv", ["install_cloud_route.py", "--config", str(target),
                                    "--container", "test-gateway", "--backups", str(backups)])
    if reject_candidate:
        with pytest.raises(subprocess.CalledProcessError):
            installer.main()
        assert target.read_bytes() == original
    else:
        installer.main()
        assert b"/answer-card/" in target.read_bytes()
    assert target.stat().st_ino == inode
    assert [p.read_bytes() for p in backups.iterdir()] == [original]
    assert calls[-1][-2:] == ["-s", "reload"]


def test_client_download_dialog_uses_exact_gateway_routes_not_renderer():
    from html.parser import HTMLParser
    from urllib.parse import urlsplit, quote, urljoin
    class Links(HTMLParser):
        links = []
        def handle_starttag(self, tag, attrs):
            values=dict(attrs)
            if tag == "a" and values.get("href", "").startswith("./downloads/"):
                self.links.append(values)
    parser = Links()
    parser.feed((ROOT / "web/static/index.html").read_text(encoding="utf-8"))
    assert len(parser.links)==2
    location = (ROOT / "deploy/nginx-cloud-location.conf").read_text(encoding="utf-8")
    expected={
        "/answer-card/downloads/answer-card-windows.exe":"答题卡生成器-Windows安装版.exe",
        "/answer-card/downloads/answer-card-macos-arm64.dmg":"答题卡生成器-macOS-arm64.dmg",
    }
    for link in parser.links:
        url=urlsplit(urljoin("https://47.109.153.33/answer-card/",link["href"]))
        assert url.scheme=="https" and url.netloc=="47.109.153.33"
        assert link["download"]==expected[url.path]
        assert not urlsplit(link["href"]).netloc
        assert link.get("target","_self")=="_self"
        route=location.split("location = "+url.path+" {",1)[1].split("}",1)[0]
        assert "alias /srv/downloads/" in route
        assert "Content-Disposition" in route and "attachment;" in route
        assert quote(link["download"]) in route
        assert "proxy_pass" not in route
        assert "Cache-Control" in route and "no-cache" in route
    mac_feed=location.split('location = /answer-card/updates/macos-arm64.json {',1)[1].split('}',1)[0]
    assert 'alias /srv/downloads/answer-card-updates/macos-arm64.json;' in mac_feed
    assert 'proxy_pass' not in mac_feed
