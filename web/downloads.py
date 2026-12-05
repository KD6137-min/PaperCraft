"""Serve only an explicitly configured installer; never expose a filesystem tree."""
from pathlib import Path
import os
from urllib.parse import quote


def installer_path(value):
    if value is None:
        return None
    path = Path(value).resolve(strict=True)
    if not path.is_file() or path.suffix.lower() != '.exe':
        raise ValueError('请指定已构建的 Windows 安装包 EXE')
    return path


def macos_package_path(value):
    if value is None:
        return None
    path = Path(value).resolve(strict=True)
    if not path.is_file() or path.suffix.lower() != '.dmg':
        raise ValueError('请指定已构建的 macOS arm64 DMG')
    return path


def send_package(handler, path, fallback_name, download_name, *, head=False):
    if path is None:
        handler.send_error(503, 'Package is not configured')
        return
    try:
        stream = path.open('rb')
    except OSError:
        handler.send_error(503, 'Package is temporarily unavailable')
        return
    with stream:
        size = os.fstat(stream.fileno()).st_size
        handler.send_response(200)
        handler.send_header('Content-Type', 'application/octet-stream')
        handler.send_header('Content-Length', str(size))
        handler.send_header('Content-Disposition', 'attachment; filename="' + fallback_name + '"; filename*=UTF-8\'\'' + quote(download_name))
        handler.send_header('Cache-Control', 'no-store')
        handler.send_header('X-Content-Type-Options', 'nosniff')
        handler.end_headers()
        if not head:
            try:
                while block := stream.read(256 * 1024):
                    handler.wfile.write(block)
            except (ConnectionError, TimeoutError):
                pass


def send_installer(handler, *, head=False):
    path = getattr(handler.server, 'app_installer', None)
    send_package(handler,path,'answer-card-windows.exe','答题卡生成器-Windows安装版.exe',head=head)


def send_macos_package(handler, *, head=False):
    send_package(handler,getattr(handler.server,'macos_package',None),'answer-card-macos-arm64.dmg','答题卡生成器-macOS-arm64.dmg',head=head)
