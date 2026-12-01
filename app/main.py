"""桌面应用入口。"""
from __future__ import annotations

import sys

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from app import APP_NAME
from app.i18n import install_translations
from app.render.fonts import ensure_fonts, ui_families
from app.ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    install_translations(app)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("JianYue")
    ensure_fonts()
    font = QFont()
    font.setFamilies(ui_families())
    font.setPointSize(9)
    app.setFont(font)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
