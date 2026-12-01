"""试卷标题文本。"""
from __future__ import annotations


def course_title(project) -> str:
    base = str(project.course_name).strip()
    variant = str(project.variant).strip()
    suffix = f" {variant}"
    if variant and base.upper().endswith(suffix.upper()):
        base = base[:-len(suffix)].rstrip()
    return f"{base}（{variant} 卷）"
