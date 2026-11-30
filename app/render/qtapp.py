"""无界面导出/测试时的 Qt 应用引导。"""
from __future__ import annotations

import os
import sys

from PySide6.QtGui import QGuiApplication


def ensure_qt_app():
    app = QGuiApplication.instance()
    if app is not None:
        return app
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QGuiApplication(sys.argv[:1])
