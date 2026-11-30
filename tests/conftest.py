from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication
    from app.render.fonts import ensure_fonts
    app = QApplication.instance()
    if app is None:
        app = QApplication(["pytest"])
    ensure_fonts()
    yield app


@pytest.fixture()
def cap100_project():
    from app.model.project import Project
    return Project.capacity_example(100)
