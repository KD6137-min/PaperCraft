"""布局入口：ProjectModel -> LayoutEngine -> LayoutResult。"""
from __future__ import annotations

from app.model.project import Project

from .pagination import build_raw_layout
from .types import LayoutResult
from .validation import validate_layout


def build_layout(project: Project, *, validate: bool = True) -> LayoutResult:
    result = build_raw_layout(project)
    if validate:
        validate_layout(result)
    else:
        result.issues = []
    return result
