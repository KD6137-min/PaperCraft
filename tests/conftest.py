from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("JYPAPER_DISABLE_SETTINGS", "1")

import pytest


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication
    from app.render.fonts import ensure_fonts
    app = QApplication.instance()
    if app is None:
        app = QApplication(["pytest"])
    from app.i18n import install_translations
    install_translations(app)
    ensure_fonts()
    yield app


@pytest.fixture()
def cap100_project():
    from app.model.project import Project
    return Project.capacity_example(100)
