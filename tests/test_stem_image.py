from __future__ import annotations

import base64
import io
from pathlib import Path

import fitz
import pytest
from PIL import Image

from app.export import export_pdf_only
from app.layout import build_layout
from app.model.project import Project
from app.storage import load_project, save_project
from app.ui.drag_handles import StemDragSession


def _png_bytes(w: int = 400, h: int = 200) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (w, h), (255, 255, 255))
    img.save(buf, "PNG")
    return buf.getvalue()


def _project_with_image() -> Project:
    project = Project.default()
    q = project.subjective_questions[0]
    q.stem_image_data = base64.b64encode(_png_bytes()).decode("ascii")
    q.stem_image_mime = "image/png"
    q.stem_rect = [12.0, 10.0, 24.0, 12.0]
    project.touch()
    return project


def test_stem_image_rect_inside_block_and_roundtrip(tmp_path: Path) -> None:
    project = _project_with_image()
    layout = build_layout(project)
    block = layout.question_layout(project.subjective_questions[0].id)
    assert block.has_stem_image and block.stem_image_rect is not None
    assert block.stem_image_rect.x >= block.rect.x
    assert block.stem_image_rect.right <= block.rect.right + 1e-6
    assert block.stem_image_rect.bottom <= block.rect.bottom + 1e-6
    path = save_project(project, tmp_path / "stem.jypaper")
    loaded = load_project(path)
    q2 = loaded.subjective_questions[0]
    assert q2.stem_image_data == project.subjective_questions[0].stem_image_data
    assert q2.stem_rect == [12.0, 10.0, 24.0, 12.0]


def test_pdf_embeds_teacher_stem_image(tmp_path: Path, qapp) -> None:
    project = _project_with_image()
    layout = build_layout(project)
    bundle = export_pdf_only(layout, tmp_path / "with_image.pdf", allow_warnings=True)
    doc = fitz.open(bundle.pdf.path)
    try:
        assert doc.page_count == layout.page_count
        assert doc[0].get_images(full=True)
    finally:
        doc.close()


def test_stem_drag_session_clamps_inside_block() -> None:
    project = _project_with_image()
    layout = build_layout(project)
    qid = project.subjective_questions[0].id
    session = StemDragSession(project, layout, qid)
    out = session.preview(1000.0, 1000.0)
    assert out is not None
    block = out.question_layout(qid)
    assert block.stem_image_rect.right <= block.rect.right + 1e-6
    assert block.stem_image_rect.bottom <= block.rect.bottom + 1e-6
    rect = session.final_rect()
    assert rect[0] > 12.0 and rect[1] >= 10.0
