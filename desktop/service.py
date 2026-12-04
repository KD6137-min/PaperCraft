"""Private loopback service with a per-launch credential, never exposed in URLs."""
from __future__ import annotations

import logging
import secrets
import threading

from web.server import Handler, MAX_BODY, create_server


class DesktopHandler(Handler):
    def log_message(self, format, *args):
        logging.getLogger('desktop.http').info(format, *args)

    def _authorized(self):
        expected = self.server.desktop_origin
        token = self.headers.get('X-Desktop-Token', '').encode('utf-8')
        valid = secrets.compare_digest(token, self.server.desktop_token.encode('ascii'))
        valid = valid and self.headers.get('Host') == expected.removeprefix('http://')
        origin = self.headers.get('Origin')
        valid = valid and (origin is None or origin == expected)
        if valid:
            return True
        # Drain only a bounded body, so a deliberate denial is not a TCP reset.
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if 0 < length <= MAX_BODY:
                self.rfile.read(length)
        except (ValueError, TimeoutError):
            pass
        self.close_connection = True
        self._json(403, {'error': '此接口仅供本机答题卡应用使用。'})
        return False

    def do_GET(self):
        if self._authorized():
            super().do_GET()

    def do_POST(self):
        if self._authorized():
            super().do_POST()


class LocalService:
    def __init__(self, workers=2):
        self.token = secrets.token_urlsafe(32)
        self.server = create_server('127.0.0.1', 0, workers, handler_class=DesktopHandler)
        self.origin = f'http://127.0.0.1:{self.server.server_port}'
        self.server.desktop_origin = self.origin
        self.server.desktop_token = self.token
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={'poll_interval': .1}, name='local-web', daemon=True)
        self._stop_lock = threading.Lock()
        self._started = False
        self._stopped = False

    def start(self):
        self.thread.start()
        self._started = True
        return self

    def stop(self):
        with self._stop_lock:
            if self._stopped:
                return
            if self._started:
                self.server.shutdown()
            self.server.server_close()
            self.server.renderer.shutdown(wait=True, cancel_futures=True)
            if self._started:
                self.thread.join(timeout=3)
            self._stopped = True
