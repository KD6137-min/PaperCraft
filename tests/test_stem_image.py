from __future__ import annotations

import base64
from pathlib import Path

import fitz
import pytest
from PySide6.QtCore import QByteArray, QBuffer, QIODevice
from PySide6.QtGui import QImage

from app.export import export_pdf_only
from app.layout import build_layout
from app.model.project import Project
from app.model.question import SubjectiveQuestion
from app.storage import load_project, save_project
from app.ui.drag_handles import StemDragSession


def _png_bytes(w: int = 400, h: int = 200) -> bytes:
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(0xffffffff)
    assert img.save(buf, "PNG")
    return bytes(data)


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
    assert rect[0] > 12.0 and rect[1] >= 2.0


def _stretched_image_project() -> Project:
    return Project(target_total_score=10.0, subjective_questions=[
        SubjectiveQuestion("image-q", "calculation", 10, 50,
                           stem_image_data=base64.b64encode(_png_bytes()).decode("ascii"),
                           stem_rect=[20.0, 20.0, 40.0, 20.0])])


def test_image_moves_vertically_through_stretched_block_and_back() -> None:
    project = _stretched_image_project()
    layout = build_layout(project)
    qid = project.subjective_questions[0].id
    block = layout.question_layout(qid)
    assert block.rect.h > project.subjective_questions[0].height_mm + 80
    session = StemDragSession(project, layout, qid)
    out = session.preview(10, 80)
    image = out.question_layout(qid).stem_image_rect
    assert image.y - block.rect.y == pytest.approx(100)
    assert image.x - block.rect.x == pytest.approx(30)
    assert session.preview(10, 80) is None
    out = session.preview(0, 0)
    assert out is not None
    assert session.final_rect() == pytest.approx(session.start_rel)


@pytest.mark.parametrize("corner", ["nw", "ne", "sw", "se"])
def test_resize_keeps_opposite_corner_and_aspect_ratio(corner) -> None:
    project = _stretched_image_project()
    layout = build_layout(project)
    session = StemDragSession(project, layout, "image-q", corner)
    dx = 12 if corner.endswith("e") else -12
    dy = 6 if corner.startswith("s") else -6
    out = session.preview(dx, dy)
    x, y, w, h = session.final_rect()
    assert w == pytest.approx(52)
    assert w / h == pytest.approx(2)
    assert (x if corner.endswith("e") else x + w) == pytest.approx(
        20 if corner.endswith("e") else 60)
    assert (y if corner.startswith("s") else y + h) == pytest.approx(
        20 if corner.startswith("s") else 40)
    block = out.question_layout("image-q")
    assert block.stem_image_rect.w == pytest.approx(w)
    session.preview(-dx, -dy)
    assert session.final_rect()[2:] == pytest.approx([28, 14])
    session.preview(dx * 100, dy * 100)
    x, y, w, h = session.final_rect()
    assert x >= 2 - 1e-6 and y >= 2 - 1e-6
    assert x + w <= block.rect.w - 2 + 1e-6
    assert y + h <= block.rect.h - 2 + 1e-6
    assert w / h == pytest.approx(2)


def test_moved_resized_image_matches_saved_project_and_pdf(tmp_path, qapp) -> None:
    project = _stretched_image_project()
    q = project.subjective_questions[0]
    session = StemDragSession(project, build_layout(project), q.id)
    session.preview(15, 90)
    q.stem_rect = session.final_rect()
    session = StemDragSession(project, build_layout(project), q.id, "se")
    session.preview(20, 10)
    q.stem_rect = session.final_rect()
    layout = build_layout(project)
    loaded = load_project(save_project(project, tmp_path / "image_edit.jypaper"))
    assert build_layout(loaded).layout_hash == layout.layout_hash
    bundle = export_pdf_only(layout, tmp_path / "image_edit.pdf", allow_warnings=True)
    expected = layout.question_layout(q.id).stem_image_rect
    with fitz.open(bundle.pdf.path) as doc:
        image = doc[0].get_image_info()[0]
        actual = fitz.Rect(image["bbox"])
        mm = 25.4 / 72
        assert [actual.x0 * mm, actual.y0 * mm, actual.width * mm, actual.height * mm] == \
            pytest.approx([expected.x, expected.y, expected.w, expected.h], abs=0.05)
