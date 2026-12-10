"""Presentation changes for the web edition, pending desktop migration."""
from __future__ import annotations

from dataclasses import replace

import fitz
from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QSizeF, QRectF
from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter, QColor

from app import APP_VERSION
from web import WEB_APP_NAME
from app.layout.types import LayoutResult
from app.model.project import Project
from app.model.units import PT_PER_MM
from app.model.units import Rect
from app.render.writing_lines import writing_line_segments
from app.render.draw_page import (
    U, BLACK, LIGHT, GRAY, DARK, _line, _text, _vtext, _rect, _brackets, _fill,
    _text_width_mm, draw_page, _stem_image, _draw_score_table, _draw_course_header,
)
from app.render.titles import course_title
from app.render.qtapp import ensure_qt_app
from web.spec import WEB_FOOTER_Y_FROM_BOTTOM_MM, WEB_TITLE_Y_MM
from web.cut_qr import first_page_qr
from web.pdf_cut_manifest import attach_cut_layout


class ScoreTableProjectView:
    """Supply dotted score-table headings to the existing page painter.

    Only multi-question score-table headings receive a dot; singleton
    sections keep their major label. Layout and question identities stay unchanged.
    This view must only be applied after layout construction, never saved or
    passed back into the layout engine.
    """

    def __init__(self, project: Project, hide_seal: bool = False):
        self._project = project
        self._hide_seal = hide_seal

    @property
    def school_name(self):
        # The shared painter's fixed title baseline is replaced below.
        return ""

    @property
    def seal_line(self):
        return self._project.seal_line and not self._hide_seal

    def __getattr__(self, name):
        return getattr(self._project, name)

    def major_sections(self):
        return [
            replace(section, major_label=section.major_label + ".")
            if section.score_mode == "per_question" and section.count > 1 else section
            for section in self._project.major_sections()
        ]


def for_web_print(layout: LayoutResult, *, hide_seal: bool = False) -> LayoutResult:
    """Return a rendering view; preserve project files and layout geometry."""
    return replace(layout, project=ScoreTableProjectView(layout.project, hide_seal))


def draw_web_seal(painter: QPainter, layout: LayoutResult, page, qr=None) -> None:
    """Draw label + writing line as a unit, readable after a clockwise turn."""
    spec, frame = layout.project.paper_spec, page.frame
    x = frame.seal_line_x
    _line(painter, x, 3.5, x, spec.height_mm - 3.5,
          0.55, BLACK, dash_mm=(3.2, 2.1))
    _vtext(painter, x - 3.6 if frame.seal_side == "left" else x + 3.6,
           spec.height_mm / 2, "答题卡密封线", 8.0)
    if frame.seal_side != "left":
        return
    painter.save()
    try:
        # After a clockwise 90° page rotation this becomes one horizontal row,
        # with each writing line following its label and below its baseline.
        slot = (frame.frame_rect.h - 16.0) / 4
        baseline = frame.frame_rect.bottom - 8.0
        if qr is not None:
            # Shift the form as a unit; the last field stays inside the paper.
            baseline = min(spec.height_mm - 5.0,
                           max(baseline + 8.0, qr.rect.bottom + 8.0 + 4 * slot - 6.0))
        painter.translate((x - 11.0) * U, baseline * U)
        painter.rotate(-90)
        # The local axis runs upward on the unrotated sheet. Reverse the list
        # so the visible top-to-bottom order matches the form's reading order.
        for index, label in enumerate(("考试日期", "班级", "姓名", "学号")):
            start = index * slot
            label_w = _text(painter, start, 0, label, 9.5)
            _line(painter, start + label_w + 1, 1.8,
                  start + slot - 8, 1.8, 0.3, BLACK)
    finally:
        painter.restore()


def draw_web_student_id(painter: QPainter, page, spec) -> None:
    """Draw the existing matrix without a second pencil-use instruction."""
    student = page.header.student
    matrix_left = student.rect.x + spec.student_region_band_mm
    hand_height = spec.student_handwrite_h_mm if student.handwrite_row else 0.0
    bottom = student.rect.y + hand_height + 10 * student.row_pitch_mm
    for rect in student.handwrite_rects:
        _rect(painter, rect.x, rect.y, rect.w, rect.h, 0.2, LIGHT)
    for column in range(1, student.digits):
        x = matrix_left + column * student.column_pitch_mm
        _line(painter, x, student.rect.y, x, bottom, 0.12, QColor(205, 205, 205))
    for bubble in student.bubbles:
        x, y = bubble.center
        _brackets(painter, x, y, student.bubble_w_mm, student.bubble_h_mm, GRAY, 0.16)
        _text(painter, x, y, bubble.value, 6.5, align="center", color=DARK, template=True)
    for marker in page.markers:
        if marker.role in ("student_id_corner_anchor", "student_id_row_anchor"):
            rect = marker.rect
            _fill(painter, rect.x, rect.y, rect.w, rect.h, BLACK)


def draw_web_info(painter: QPainter, layout: LayoutResult, page) -> None:
    """Compact first-page fields and one readable instruction box."""
    info = page.header.info_rect
    project = layout.project
    lines = (
        ("考试时间：", f"{project.exam_duration_min} 分钟"),
        ("课程名称：", project.course_name),
        ("适用班级：", project.class_names),
    )
    for index, (label, value) in enumerate(lines):
        y = info.y + 5.5 + 9.3 * index
        x = info.x + 1.5
        _text(painter, x, y, label, 9.2, bold=True)
        start = x + _text_width_mm(painter, label, 9.2, True)
        available = info.right - 1.5 - start
        shown = _text(painter, start, y, value, 9.2, max_width_mm=max(2.0, available))
        line_length = max(12.0, min(available, max(shown + 2.0, 26.0)))
        _line(painter, start, y + 1.9, start + line_length, y + 1.9, 0.25, BLACK)

    box_x, box_y = info.x + 1.0, info.y + 29.5
    box_w, box_h = info.w - 2.0, 18.0
    _rect(painter, box_x, box_y, box_w, box_h, 0.22, BLACK)
    for index, note in enumerate((
        "答题请将答案写至对应答题框内，",
        "写出框视为答题无效；请在答题卡上作答.",
        "客观题请用2B铅笔填涂.",
    )):
        _text(painter, box_x + 1.7, box_y + 3.6 + 5.1 * index,
              note, 7.8, max_width_mm=box_w - 3.4)


def draw_web_page(painter: QPainter, layout: LayoutResult, page, *, cut_qr=None) -> None:
    print_layout = for_web_print(layout, hide_seal=True)
    # Draw the header separately so alternating column backgrounds precede the
    # existing vector glyphs and brackets, without rasterizing or obscuring them.
    # Keep boundary geometry for editing and scan anchors, but omit printed
    # separator rules between subjective questions in both SVG and PDF.
    draw_page(painter, print_layout,
              replace(page, header=None, boundaries=[], footer_text=""), preview=False)
    frame = page.frame.frame_rect
    _text(painter, frame.cx, WEB_TITLE_Y_MM, layout.project.school_name, 11.0,
          bold=True, align="center", max_width_mm=frame.w - 10)
    _text(painter, frame.cx,
          page.frame.height_mm - WEB_FOOTER_Y_FROM_BOTTOM_MM,
          page.footer_text, 7.0, align="center", max_width_mm=frame.w - 20)
    if page.header:
        spec = layout.project.paper_spec
        student = page.header.student
        hand_height = spec.student_handwrite_h_mm if student.handwrite_row else 0.0
        matrix_left = student.rect.x + spec.student_region_band_mm
        for column in range(0, student.digits, 2):
            painter.fillRect(QRectF(
                (matrix_left + column * student.column_pitch_mm) * U,
                (student.rect.y + hand_height) * U,
                student.column_pitch_mm * U,
                10 * student.row_pitch_mm * U,
            ), QColor(235, 235, 235))
        draw_web_info(painter, print_layout, page)
        draw_web_student_id(painter, page, spec)
        _draw_score_table(painter, print_layout, page)
        _draw_course_header(painter, print_layout, page)
    # The shared painter places fill underlines near the top of each block.
    # Relocate them only in the web print view, preserving the desktop painter.
    by_id = {q.id: q for q in layout.project.subjective_questions}
    singleton_ids = {section.question_ids[0] for section in layout.project.major_sections()
                     if section.category == 'subjective' and section.count == 1}
    for block in (b for source in layout.pages for b in source.subjective_blocks):
        parts = getattr(block, "continuations", [])
        if not parts and getattr(block, "continuation_rect", None):
            parts = [{"page_index": block.continuation_page_index,
                      "question_rect": block.continuation_rect.to_dict()}]
        for part in parts:
            if part["page_index"] != page.page_index:
                continue
            rect = part["question_rect"]
            x, y, w, h = (rect[key] for key in ("x", "y", "w", "h"))
            painter.save()
            try:
                painter.setClipRect(QRectF(x * U, y * U, w * U, h * U))
                _text(painter, x + 4, y + min(4, h / 2),
                      ('（续答）' if block.question_id in singleton_ids else f"（续第{block.minor_number}题）"), min(8, h * 2), color=DARK,
                      max_width_mm=max(1, w - 8))
            finally:
                painter.restore()
            if block.kind == "fill":
                _line(painter, x + 24, y + h - 2.2, x + w - 12, y + h - 2.2, 0.35, BLACK)
            elif block.kind == "english_writing":
                answer = part.get("answer_roi")
                roi = Rect(**answer) if answer else Rect(x + 8, y + 2, w - 16, h - 4)
                for x1, baseline, x2 in writing_line_segments(roi, header_bottom=y + 8):
                    _line(painter, x1, baseline, x2, baseline, 0.18, GRAY)
    for block in page.subjective_blocks:
        if block.kind != "fill":
            continue
        if block.fill_slots is not None:
            for slot in block.fill_slots:
                _line(painter, slot['x'], slot['y'], slot['x'] + slot['w'], slot['y'], .35, BLACK)
                if slot['separator']:
                    _text(painter, slot['x'] + slot['w'] + .5, slot['y'] - .5, '、', 9.5)
            continue
        rect = block.rect
        x1, x2 = rect.x + 24.0, rect.right - 12.0
        painter.save()
        try:
            painter.fillRect(QRectF((x1 - 0.6) * U, (rect.y + 4.5) * U,
                                    (x2 - x1 + 1.2) * U, 2.7 * U), QColor(255, 255, 255))
            q = by_id.get(block.question_id)
            if q is not None and q.has_stem_image and block.stem_image_rect is not None:
                image = _stem_image(q)
                if image is not None and not image.isNull():
                    sr = block.stem_image_rect
                    painter.drawImage(QRectF(sr.x * U, sr.y * U,
                                            sr.w * U, sr.h * U), image)
            baseline = rect.bottom - 2.2
            _line(painter, x1, baseline, x2, baseline, 0.35, BLACK)
        finally:
            painter.restore()
    qr = (cut_qr or first_page_qr(layout)) if page.page_index == 1 else None
    if layout.project.seal_line:
        draw_web_seal(painter, layout, page, qr)
    if qr is not None:
        painter.save()
        try:
            painter.setRenderHint(QPainter.Antialiasing, False)
            rect, step = qr.rect, qr.module_mm
            painter.fillRect(QRectF(rect.x * U, rect.y * U, rect.w * U, rect.h * U),
                             QColor(255, 255, 255))
            # Draw runs as vectors so scaling and PDF export stay sharp.
            for row, values in enumerate(qr.matrix):
                start = None
                for column, dark in enumerate((*values, False)):
                    if dark and start is None:
                        start = column
                    elif not dark and start is not None:
                        painter.fillRect(QRectF((rect.x + start * step) * U,
                            (rect.y + row * step) * U, (column - start) * step * U,
                            step * U), BLACK)
                        start = None
        finally:
            painter.restore()


def web_pdf_bytes(layout: LayoutResult) -> bytes:
    """Draw once as vectors for both the browser preview and PDF downloads.

    Layout validation is handled by the caller: invalid layouts must remain
    previewable even though they cannot be exported.
    """
    ensure_qt_app()
    spec = layout.project.paper_spec
    cut_qr = first_page_qr(layout)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    writer = QPdfWriter(buffer)
    writer.setResolution(1200)
    writer.setPageSize(QPageSize(QSizeF(spec.width_mm, spec.height_mm), QPageSize.Millimeter))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter)
    writer.setTitle(course_title(layout.project))
    writer.setCreator(f"{WEB_APP_NAME} {APP_VERSION} · Web")
    painter = QPainter()
    if not painter.begin(writer):
        raise RuntimeError("无法创建答题卡绘制设备。")
    try:
        scale = writer.resolution() / 25.4 / U
        for index, page in enumerate(layout.pages):
            if index:
                writer.newPage()
            painter.resetTransform()
            painter.scale(scale, scale)
            draw_web_page(painter, layout, page, cut_qr=cut_qr)
    finally:
        painter.end()
    del writer  # Finish the PDF trailer before reading the buffer.
    with fitz.open(stream=bytes(buffer.data()), filetype="pdf") as document:
        for page in document:
            old_height = page.rect.height
            page.set_mediabox(fitz.Rect(0, max(0, old_height - spec.height_mm * PT_PER_MM),
                                       spec.width_mm * PT_PER_MM, old_height))
        attach_cut_layout(document, layout, qr_payload=cut_qr.payload)
        from web.pdf_cut_manifest import read_cut_layout
        read_cut_layout(document)  # Verify before it reaches the teacher.
        return document.tobytes(garbage=3, deflate=True)


def svg_previews(layout: LayoutResult) -> list[bytes]:
    with fitz.open(stream=web_pdf_bytes(layout), filetype="pdf") as document:
        # Outline glyphs so the browser needs no locally installed print fonts.
        return [page.get_svg_image(text_as_path=True).encode("utf-8") for page in document]
