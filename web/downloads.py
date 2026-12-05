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


def send_installer(handler, *, head=False):
    path = getattr(handler.server, 'app_installer', None)
    if path is None:
        handler.send_error(503, 'Installer is not configured')
        return
    try:
        stream = path.open('rb')
    except OSError:
        handler.send_error(503, 'Installer is temporarily unavailable')
        return
    with stream:
        size = os.fstat(stream.fileno()).st_size
        handler.send_response(200)
        handler.send_header('Content-Type', 'application/octet-stream')
        handler.send_header('Content-Length', str(size))
        handler.send_header('Content-Disposition', 'attachment; filename="answer-card-windows.exe"; filename*=UTF-8\'\'' + quote('答题卡生成器-安装版.exe'))
        handler.send_header('Cache-Control', 'no-store')
        handler.send_header('X-Content-Type-Options', 'nosniff')
        handler.end_headers()
        if not head:
            try:
                while block := stream.read(256 * 1024):
                    handler.wfile.write(block)
            except (ConnectionError, TimeoutError):
                pass  # A browser may cancel a large installer download.
