"""预览与 PDF 共享的页面绘制指令。

坐标系：0.1 mm 为绘制单位（U=10）。预览与 PDF 只做缩放，不做重新排版。
调试层、选中高亮和拖动提示只允许在预览调用时开启，绝不写入印刷 PDF。
"""
from __future__ import annotations

import base64
import hashlib

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QImageReader, QPainter, QPen

from app.layout.types import LayoutResult, PageLayout
from app.model.template_spec import PaperSpec
from app.render.writing_lines import writing_line_segments

U = 10.0  # 1 mm = 10 绘制单位

BLACK = QColor(0, 0, 0)
DARK = QColor(35, 35, 35)
GRAY = QColor(120, 120, 120)
LIGHT = QColor(190, 190, 190)
PALE = QColor(150, 150, 150)
DEBUG_RED = QColor(210, 30, 30)
DEBUG_BLUE = QColor(20, 90, 220)
DEBUG_GREEN = QColor(0, 140, 70)
DEBUG_ORANGE = QColor(230, 130, 0)
SELECT_BLUE = QColor(30, 110, 230)

_STEM_CACHE: dict[str, QImage] = {}
_PREVIEW_MODE = False


def _stem_image(question) -> QImage | None:
    data = getattr(question, "stem_image_data", "")
    if not data:
        return None
    original=getattr(question,'_stem_image_path',None)
    if original:
        key='local:'+data
        image=_STEM_CACHE.get(key)
        if image is None:
            # Never retain every full-resolution photo in the renderer at once.
            _STEM_CACHE.clear()
            reader=QImageReader(original);reader.setAutoTransform(True);image=reader.read()
            if image.isNull():raise ValueError('题图原图读取失败或内存不足，已取消导出')
            _STEM_CACHE[key]=image
        return image
    key = hashlib.sha256(data.encode("ascii", "ignore")).hexdigest()
    image = _STEM_CACHE.get(key)
    if image is None:
        try:
            raw = base64.b64decode(data, validate=False)
            image = QImage.fromData(raw)
        except Exception:
            image = QImage()
        _STEM_CACHE[key] = image
    return None if image.isNull() else image


def _u(v: float) -> float:
    return v * U


def _font(painter: QPainter, pt: float, bold: bool = False, family: str | None = None,
          heading: bool = False, template: bool = False) -> QFont:
    dpi = painter.device().logicalDpiY() or 96.0
    from .fonts import body_families, heading_families, ui_families
    f = QFont(family or _family())
    preview = _PREVIEW_MODE
    if family:
        f.setFamilies([family])
    elif preview and not template:
        f.setFamilies(ui_families())   # 普通文字预览用屏幕字体，避免小字号衬线发糊
    else:
        f.setFamilies(heading_families() if heading else body_families())
    f.setPointSizeF(max(0.05, pt * 25.4 * U / dpi))
    if preview and bold:
        f.setWeight(QFont.Weight.Normal if template else QFont.Weight.Medium)
    else:
        f.setBold(bold)
    f.setHintingPreference(QFont.PreferNoHinting)
    return f


_FAMILY_CACHE: str | None = None


def _family() -> str:
    global _FAMILY_CACHE
    if _FAMILY_CACHE is None:
        from .fonts import ensure_fonts
        _FAMILY_CACHE = ensure_fonts()
    return _FAMILY_CACHE


def _pen(painter: QPainter, width_mm: float, color: QColor = BLACK,
         dash_mm: tuple[float, ...] | None = None) -> None:
    pen = QPen(color)
    pen.setWidthF(max(0.01, width_mm * U))
    pen.setCapStyle(Qt.FlatCap)
    pen.setJoinStyle(Qt.MiterJoin)
    if dash_mm:
        pen.setDashPattern([max(0.1, d / max(width_mm, 1e-3)) for d in dash_mm])
    painter.setPen(pen)


def _line(painter: QPainter, x1: float, y1: float, x2: float, y2: float,
          width_mm: float = 0.3, color: QColor = BLACK,
          dash_mm: tuple[float, ...] | None = None) -> None:
    _pen(painter, width_mm, color, dash_mm)
    painter.drawLine(_u(x1), _u(y1), _u(x2), _u(y2))


def _rect(painter: QPainter, x: float, y: float, w: float, h: float,
          width_mm: float = 0.3, color: QColor = BLACK, fill: QColor | None = None) -> None:
    _pen(painter, width_mm, color)
    painter.setBrush(fill if fill is not None else Qt.NoBrush)
    painter.drawRect(QRectF(_u(x), _u(y), _u(w), _u(h)))


def _fill(painter: QPainter, x: float, y: float, w: float, h: float, color: QColor) -> None:
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    painter.drawRect(QRectF(_u(x), _u(y), _u(w), _u(h)))


def _text_width_mm(painter: QPainter, text: str, pt: float, bold: bool = False) -> float:
    fm = QFontMetricsF(_font(painter, pt, bold), painter.device())
    return fm.horizontalAdvance(text) / U


def _text(painter: QPainter, x: float, cy: float, text: str, pt: float, *,
          bold: bool = False, color: QColor = BLACK, align: str = "left",
          max_width_mm: float | None = None, family: str | None = None,
          heading: bool = False, template: bool = False) -> float:
    font = _font(painter, pt, bold, family, heading=heading, template=template)
    fm = QFontMetricsF(font, painter.device())
    painter.setFont(font)
    painter.setPen(QPen(color))
    if max_width_mm is not None:
        text = fm.elidedText(text, Qt.ElideRight, int(max_width_mm * U))
    width = fm.horizontalAdvance(text)
    height = fm.height()
    if align == "center":
        rect = QRectF(_u(x) - width / 2, _u(cy) - height / 2, width, height)
        flags = Qt.AlignCenter
    elif align == "right":
        rect = QRectF(_u(x) - width, _u(cy) - height / 2, width, height)
        flags = Qt.AlignRight | Qt.AlignVCenter
    else:
        rect = QRectF(_u(x), _u(cy) - height / 2, width, height)
        flags = Qt.AlignLeft | Qt.AlignVCenter
    painter.drawText(rect, flags, text)
    return width / U


def _text_left_elided(painter: QPainter, x: float, cy: float, text: str, pt: float,
                      max_width_mm: float, *, bold: bool = False, color: QColor = BLACK,
                      heading: bool = False) -> None:
    font = _font(painter, pt, bold, heading=heading)
    fm = QFontMetricsF(font, painter.device())
    elided = fm.elidedText(text, Qt.ElideRight, max(0, int(max_width_mm * U)))
    painter.setFont(font)
    painter.setPen(QPen(color))
    h = fm.height()
    painter.drawText(QRectF(_u(x), _u(cy) - h / 2, _u(max_width_mm), h),
                     int(Qt.AlignLeft | Qt.AlignVCenter), elided)


def _vtext(painter: QPainter, x: float, cy: float, text: str, pt: float,
           color: QColor = BLACK) -> None:
    font = _font(painter, pt)
    fm = QFontMetricsF(font, painter.device())
    w = fm.horizontalAdvance(text)
    h = fm.height()
    painter.save()
    painter.translate(_u(x), _u(cy))
    painter.rotate(-90)
    painter.setFont(font)
    painter.setPen(QPen(color))
    painter.drawText(QRectF(-w / 2, -h / 2, w, h), int(Qt.AlignCenter), text)
    painter.restore()


def _brackets(painter: QPainter, cx: float, cy: float, w: float, h: float,
              color: QColor = GRAY, width_mm: float = 0.15) -> None:
    half = h / 2.0
    tick = min(0.4, h * 0.22)
    left = cx - w / 2.0
    right = cx + w / 2.0
    _line(painter, left, cy - half, left, cy + half, width_mm, color)
    _line(painter, left, cy - half, left + tick, cy - half, width_mm, color)
    _line(painter, left, cy + half, left + tick, cy + half, width_mm, color)
    _line(painter, right, cy - half, right, cy + half, width_mm, color)
    _line(painter, right, cy - half, right - tick, cy - half, width_mm, color)
    _line(painter, right, cy + half, right - tick, cy + half, width_mm, color)


# ---------------------------------------------------------------- 页面元素
def _draw_global_markers(painter: QPainter, page: PageLayout) -> None:
    for m in page.markers:
        if m.role in ("page_corner", "page_direction"):
            _fill(painter, m.rect.x, m.rect.y, m.rect.w, m.rect.h, BLACK)


def _draw_title_footer(painter: QPainter, result: LayoutResult, page: PageLayout) -> None:
    project = result.project
    spec = page.frame
    center_x = spec.frame_rect.cx
    _text(painter, center_x, 8.6, project.school_name, 11.0, bold=True, align="center",
          max_width_mm=spec.frame_rect.w - 10)
    _text(painter, center_x, spec.height_mm - 5.6, page.footer_text, 7.0, align="center",
          max_width_mm=spec.frame_rect.w - 20)


def _draw_seal(painter: QPainter, result: LayoutResult, page: PageLayout, spec: PaperSpec) -> None:
    if not result.project.seal_line:
        return
    frame = page.frame
    x = frame.seal_line_x
    # 模板密封线几乎贯穿整张纸高度
    _line(painter, x, 3.5, x, spec.height_mm - 3.5,
          0.55, BLACK, dash_mm=(3.2, 2.1))
    seal_text_x = x - 3.6 if frame.seal_side == "left" else x + 3.6
    _vtext(painter, seal_text_x, spec.height_mm / 2.0, "试卷密封线", 8.0)
    if frame.seal_side == "left":
        labels = ["学号", "班级", "姓名", "考试日期"]
        top = frame.frame_rect.y
        h = frame.frame_rect.h
        for i, label in enumerate(labels):
            cy = top + h * (0.2 + 0.2 * i)
            _vtext(painter, frame.seal_line_x - 11.0, cy, label, 9.5)
            # 横线在字段右侧
            _line(painter, frame.seal_line_x - 9.5, cy,
                  frame.seal_line_x - 2.0, cy, 0.3, LIGHT)
    # 偶数页没有姓名学号区，只保留密封线与“试卷密封线”文字


def _draw_frame(painter: QPainter, page: PageLayout, spec: PaperSpec) -> None:
    f = page.frame.frame_rect
    _rect(painter, f.x, f.y, f.w, f.h, spec.frame_line_width_mm, BLACK)
    _line(painter, page.frame.divider_x, f.y, page.frame.divider_x, f.bottom,
          spec.divider_line_width_mm, BLACK)


def _draw_info(painter: QPainter, result: LayoutResult, page: PageLayout) -> None:
    project = result.project
    h = page.header
    if h is None:
        return
    info = h.info_rect
    lines = [
        ("考试时间：", f"{project.exam_duration_min} 分钟"),
        ("课程名称：", project.course_name),
        ("适用班级：", project.class_names),
    ]
    y = info.y + 6.5
    for label, value in lines:
        _text(painter, info.x + 1.5, y, label, 9.2, bold=True)
        lw = _text_width_mm(painter, label, 9.2, True)
        start = info.x + 1.5 + lw
        avail = info.right - 1.5 - start
        shown = _text(painter, start, y, value, 9.2, max_width_mm=max(2.0, avail))
        line_len = max(12.0, min(avail, max(shown + 2.0, 26.0)))
        _line(painter, start, y + 1.9, start + line_len, y + 1.9, 0.25, BLACK)
        y += 16.0
    notes = ["答题请将答案写至对应答题框内，写出框视为答题无效"]
    note_y = info.y + 45.0
    for note in notes:
        _text(painter, info.x + 1.5, note_y, note, 6.2, color=QColor(40, 40, 40),
              max_width_mm=info.w - 3.0)
        note_y += 4.6


def _draw_student_id(painter: QPainter, page: PageLayout, spec: PaperSpec) -> None:
    h = page.header
    if h is None:
        return
    s = h.student
    r = s.rect
    matrix_x = r.x + spec.student_region_band_mm
    matrix_w = s.digits * spec.student_column_pitch_mm
    hand_h = spec.student_handwrite_h_mm if s.handwrite_row else 0.0
    hand_top = r.y
    rows_bottom = hand_top + hand_h + 10 * spec.student_row_pitch_mm
    for rect in s.handwrite_rects:
        _rect(painter, rect.x, rect.y, rect.w, rect.h, 0.2, LIGHT)
    for i in range(1, s.digits):
        x = matrix_x + i * spec.student_column_pitch_mm
        _line(painter, x, hand_top, x, rows_bottom, 0.12, QColor(205, 205, 205))
    for bubble in s.bubbles:
        cx, cy = bubble.center
        _brackets(painter, cx, cy, s.bubble_w_mm, s.bubble_h_mm, GRAY, 0.16)
        _text(painter, cx, cy, bubble.value, 6.5, align="center", color=DARK,
              template=True)
    for m in page.markers:
        if m.role in ("student_id_corner_anchor", "student_id_row_anchor"):
            _fill(painter, m.rect.x, m.rect.y, m.rect.w, m.rect.h, BLACK)
    _text(painter, matrix_x + matrix_w / 2.0, r.bottom - 2.6,
          "请用2B铅笔填涂，修改时擦干净", 4.5, align="center", color=GRAY,
          max_width_mm=matrix_w)


def _draw_score_table(painter: QPainter, result: LayoutResult, page: PageLayout) -> None:
    h = page.header
    if h is None or h.score_table_rect is None:
        return
    project = result.project
    r = h.score_table_rect
    majors = project.major_sections()
    columns: list[tuple[str, str]] = []
    for major in majors:
        if major.score_mode == "per_question" and major.count > 1:
            for qid in major.question_ids:
                columns.append((f"{major.major_label}{major.minor_numbers[qid]}", ""))
        else:
            numbers = list(major.minor_numbers.values())
            question_range = f"{min(numbers)}-{max(numbers)}" if major.category == "objective" and numbers else ""
            columns.append((major.major_label, question_range))
    while len(columns) < 6:
        columns.append(("", ""))
    label_w = 15.0
    total_w = 15.0
    n = max(1, len(columns))
    col_w = (r.w - label_w - total_w) / n
    # Two centered lines share the objective header cell, with no divider between them.
    header_h = r.h * 9 / 22 if any(question_range for _, question_range in columns) else r.h / 3
    row_h = (r.h - header_h) / 2
    scores_y = r.y + header_h
    signature_y = scores_y + row_h
    _rect(painter, r.x, r.y, r.w, r.h, 0.35, BLACK)
    _line(painter, r.x, scores_y, r.right, scores_y, 0.35, BLACK)
    _line(painter, r.x, signature_y, r.right, signature_y, 0.35, BLACK)
    _line(painter, r.x + label_w, r.y, r.x + label_w, r.bottom, 0.35, BLACK)
    x_total = r.right - total_w
    _line(painter, x_total, r.y, x_total, r.bottom, 0.35, BLACK)
    # 竖线只贯穿题号/分数两行；签名行合并
    for i in range(1, n):
        x = r.x + label_w + col_w * i
        _line(painter, x, r.y, x, signature_y, 0.3, BLACK)
    _text(painter, r.x + label_w / 2.0, r.y + header_h * 0.5, "题号", 7.5,
          align="center", bold=True, max_width_mm=label_w - 1, template=True)
    _text(painter, r.x + label_w / 2.0, scores_y + row_h * 0.5, "分数", 7.5,
          align="center", bold=True, max_width_mm=label_w - 1, template=True)
    _text(painter, r.x + label_w / 2.0, signature_y + row_h * 0.5, "阅卷教师签名", 6.6,
          align="center", bold=False, max_width_mm=label_w - 1, template=True)
    for i, (header, question_range) in enumerate(columns):
        cx = r.x + label_w + col_w * (i + 0.5)
        _text(painter, cx, r.y + header_h * (0.28 if question_range else 0.5), header, 7.2, align="center",
              max_width_mm=col_w - 0.6, template=True)
        if question_range:
            _text(painter, cx, r.y + header_h * 0.72, question_range, 6.6, align="center",
                  max_width_mm=col_w - 0.6, template=True)
    _text(painter, x_total + total_w / 2.0, r.y + header_h * 0.5, "总分", 7.5,
          align="center", bold=True, max_width_mm=total_w - 1, template=True)
    # 分数/总分单元格留空，由阅卷教师填写；签名行跨所有题号列合并
    _ = project.total_score


def _draw_course_header(painter: QPainter, result: LayoutResult, page: PageLayout) -> None:
    h = page.header
    if h is None:
        return
    project = result.project
    from .titles import course_title
    title = course_title(project)
    _text(painter, h.title_rect.cx, h.title_rect.cy, title, 12.0, bold=True, align="center",
          max_width_mm=h.title_rect.w - 4, heading=True)



def _draw_section_headers(painter: QPainter, page: PageLayout) -> None:
    for header in page.section_headers:
        r = header.rect
        _text(painter, r.x + 2.0, r.cy, header.text, 9.0, bold=True,
              max_width_mm=r.w - 4.0, heading=True)
        if header.note:
            _text(painter, r.right - 2.0, r.cy, header.note, 6.2,
                  align="right", max_width_mm=r.w * 0.35)


def _objective_option_label(kind: str, value: str) -> str:
    # Presentation only: keep stored values, option indices and recognition geometry unchanged.
    return {"对": "√", "错": "×"}.get(value, value) if kind == "judge" else value


def _draw_objective(painter: QPainter, page: PageLayout, spec: PaperSpec) -> None:
    for row in page.objective_rows:
        x0 = row.rect.x
        x1 = row.rect.right
        content_x1 = x1 - spec.objective_side_band_mm
        content_x0 = x0 + spec.objective_side_band_mm
        _line(painter, content_x0, row.rect.y, content_x1, row.rect.y, 0.3, BLACK)
        _line(painter, content_x0, row.rect.bottom, content_x1, row.rect.bottom, 0.3, BLACK)
    for q in page.objective_questions:
        _text(painter, q.number_center[0], q.number_center[1], str(q.minor_number), 7.0,
              align="center", bold=False, template=True)
        for m in page.markers:
            if m.role == "objective_question_anchor" and m.owner_id == q.question_id:
                _fill(painter, m.rect.x, m.rect.y, m.rect.w, m.rect.h, BLACK)
        for bubble in q.bubbles:
            cx, cy = bubble.center
            _brackets(painter, cx, cy, spec.objective_bubble_w_mm, spec.objective_bubble_h_mm,
                      GRAY, 0.17)
            _text(painter, cx, cy, _objective_option_label(q.kind, bubble.value), 7.2, align="center", color=DARK,
                  template=True)
    for row in page.objective_rows:
        for m in page.markers:
            if m.role == "objective_row_anchor" and m.owner_id == row.id:
                _fill(painter, m.rect.x, m.rect.y, m.rect.w, m.rect.h, BLACK)


def _draw_subjective(painter: QPainter, result: LayoutResult, page: PageLayout,
                     spec: PaperSpec) -> None:
    project = result.project
    by_id = {q.id: q for q in project.subjective_questions}
    singleton_ids = {section.question_ids[0] for section in project.major_sections()
                     if section.category == 'subjective' and section.count == 1}
    for bound in page.boundaries:
        # 填空题用横线，不画题框分隔线；其他题只在相邻两题之间画分隔线
        if not (bound.above_question_id and bound.below_question_id):
            continue
        above = by_id.get(bound.above_question_id)
        below = by_id.get(bound.below_question_id)
        if (above and above.kind == "fill") or (below and below.kind == "fill"):
            continue
        _line(painter, bound.x1, bound.y, bound.x2, bound.y,
              spec.subjective_line_width_mm, BLACK)
    for b in page.subjective_blocks:
        rect = b.rect
        q = by_id.get(b.question_id)
        if q is not None and q.has_stem_image and b.stem_image_rect is not None:
            image = _stem_image(q)
            if image is not None and not image.isNull():
                sr = b.stem_image_rect
                painter.drawImage(QRectF(_u(sr.x), _u(sr.y), _u(sr.w), _u(sr.h)), image)
        if b.kind == "english_writing":
            for x1, y, x2 in writing_line_segments(
                    b.answer_roi, header_bottom=b.header_rect.bottom, image=b.stem_image_rect):
                _line(painter, x1, y, x2, y, 0.18, GRAY)
        if b.kind == "fill":
            if b.question_id not in singleton_ids:
                _text(painter, rect.x + 10.0, rect.y + 5.0, f"{b.minor_number}、", 9.5,
                      bold=True, template=True)
            if getattr(b, "fill_slots", None) is None:
                _line(painter, rect.x + 24.0, rect.y + 5.8, rect.right - 12.0,
                      rect.y + 5.8, 0.35, BLACK)
            continue
        prefix = '' if b.question_id in singleton_ids else f"第{b.minor_number}题"
        text = f"{prefix}（{b.score:g}分）"
        w = _text(painter, rect.x + 10.0, rect.y + 4.0, text, 9.5, bold=True,
                  template=True)
        if q and q.hint:
            _text(painter, rect.x + 10.0 + w + 3.0, rect.y + 4.0, q.hint, 7.0,
                  max_width_mm=rect.w - 20 - w - 3, color=QColor(60, 60, 60))
    for m in page.markers:
        if m.role == "subjective_boundary_anchor":
            _fill(painter, m.rect.x, m.rect.y, m.rect.w, m.rect.h, BLACK)


def _draw_debug(painter: QPainter, page: PageLayout, spec: PaperSpec) -> None:
    for m in page.markers:
        _rect(painter, m.rect.x, m.rect.y, m.rect.w, m.rect.h, 0.12, DEBUG_RED)
        _text(painter, m.rect.x, m.rect.y - 1.0, m.id, 3.2, color=DEBUG_RED,
              max_width_mm=28)
    for q in page.objective_questions:
        for bubble in q.bubbles:
            r = bubble.rect
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(20, 90, 220, 40))
            painter.drawRect(QRectF(_u(r.x), _u(r.y), _u(r.w), _u(r.h)))
            _rect(painter, r.x, r.y, r.w, r.h, 0.1, DEBUG_BLUE)
    if page.header:
        for bubble in page.header.student.bubbles:
            r = bubble.rect
            _rect(painter, r.x, r.y, r.w, r.h, 0.08, QColor(0, 150, 170))
        _rect(painter, page.header.student.rect.x, page.header.student.rect.y,
              page.header.student.rect.w, page.header.student.rect.h, 0.15, DEBUG_ORANGE)
    for b in page.subjective_blocks:
        _rect(painter, b.rect.x, b.rect.y, b.rect.w, b.rect.h, 0.15, DEBUG_GREEN)
        _rect(painter, b.answer_roi.x, b.answer_roi.y, b.answer_roi.w, b.answer_roi.h,
              0.12, DEBUG_ORANGE)
        _text(painter, b.rect.x + 2, b.rect.y + b.rect.h - 2, f"roi {b.answer_roi.w:.0f}×{b.answer_roi.h:.0f}",
              3.2, color=DEBUG_ORANGE)
    for bound in page.boundaries:
        _line(painter, bound.x1, bound.y, bound.x2, bound.y, 0.2, DEBUG_GREEN)
    for header in page.section_headers:
        _rect(painter, header.rect.x, header.rect.y, header.rect.w, header.rect.h, 0.12, DEBUG_ORANGE)


def _draw_selection(painter: QPainter, page: PageLayout, selected_ids: set[str]) -> None:
    if not selected_ids:
        return
    for q in page.objective_questions:
        if q.question_id in selected_ids:
            r = q.question_rect
            _fill(painter, r.x, r.y, r.w, r.h, QColor(30, 110, 230, 35))
            _rect(painter, r.x, r.y, r.w, r.h, 0.25, SELECT_BLUE)
    for b in page.subjective_blocks:
        if b.question_id in selected_ids:
            r = b.rect
            _fill(painter, r.x, r.y, r.w, r.h, QColor(30, 110, 230, 26))
            _rect(painter, r.x, r.y, r.w, r.h, 0.3, SELECT_BLUE)


def _draw_hover_boundary(painter: QPainter, page: PageLayout, boundary_id: str | None,
                         drag_text: str | None) -> None:
    if not boundary_id:
        return
    for b in page.boundaries:
        if b.id == boundary_id:
            _line(painter, b.x1, b.y, b.x2, b.y, 0.55, SELECT_BLUE)
            for x in (b.x1 + 2.0, b.x2 - 2.0):
                painter.setPen(Qt.NoPen)
                painter.setBrush(SELECT_BLUE)
                painter.drawEllipse(QRectF(_u(x - 0.7), _u(b.y - 0.7), _u(1.4), _u(1.4)))
            if drag_text:
                _text(painter, (b.x1 + b.x2) / 2, b.y - 4.0, drag_text, 7.0,
                      align="center", color=SELECT_BLUE)
            return


def draw_page(painter: QPainter, result: LayoutResult, page: PageLayout, *,
              debug: bool = False, selected_ids: frozenset[str] | set[str] = frozenset(),
              hover_boundary_id: str | None = None, drag_text: str | None = None,
              preview: bool = False) -> None:
    """绘制一页。调用方负责将 painter 缩放到 0.1 mm 单位。"""
    spec = result.project.paper_spec
    global _PREVIEW_MODE
    previous = _PREVIEW_MODE
    _PREVIEW_MODE = preview
    painter.save()
    try:
        _draw_page_body(painter, result, page, debug=debug, selected_ids=selected_ids,
                        hover_boundary_id=hover_boundary_id, drag_text=drag_text,
                        preview=preview)
    finally:
        painter.restore()
        _PREVIEW_MODE = previous


def _draw_page_body(painter: QPainter, result: LayoutResult, page: PageLayout, *,
                    debug: bool, selected_ids, hover_boundary_id: str | None,
                    drag_text: str | None, preview: bool) -> None:
    spec = result.project.paper_spec
    painter.setRenderHint(QPainter.Antialiasing, preview)
    # 纸张底色（预览需要；PDF 默认白底）
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(255, 255, 255))
    painter.drawRect(QRectF(0, 0, _u(spec.width_mm), _u(spec.height_mm)))

    _draw_title_footer(painter, result, page)
    _draw_global_markers(painter, page)
    if result.project.seal_line:
        _draw_seal(painter, result, page, spec)
    _draw_frame(painter, page, spec)
    if page.header:
        _draw_info(painter, result, page)
        _draw_student_id(painter, page, spec)
        _draw_score_table(painter, result, page)
        _draw_course_header(painter, result, page)
    _draw_section_headers(painter, page)
    _draw_objective(painter, page, spec)
    _draw_subjective(painter, result, page, spec)
    if preview:
        _draw_selection(painter, page, set(selected_ids))
        _draw_hover_boundary(painter, page, hover_boundary_id, drag_text)
    if debug:
        _draw_debug(painter, page, spec)
