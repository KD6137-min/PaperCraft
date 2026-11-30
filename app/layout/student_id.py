"""首页学号填涂矩阵布局（竖列：一位一列，0–9 自上而下）。"""
from __future__ import annotations

from app.model.template_spec import ColumnGeom, PaperSpec
from app.model.units import Rect

from .types import Marker, StudentBubble, StudentIdLayout


def build_student_id_layout(spec: PaperSpec, *, page_index: int, column: ColumnGeom,
                            digits: int, handwrite_row: bool,
                            header_top: float) -> tuple[StudentIdLayout, list[Marker]]:
    digits = max(1, int(digits))
    region_w = digits * spec.student_column_pitch_mm + 2 * spec.student_region_band_mm
    inner = column.inner_rect
    region_x = round(inner.right - region_w, 6)
    title_h = spec.student_title_h_mm
    colidx_h = spec.student_column_index_h_mm
    hand_h = spec.student_handwrite_h_mm if handwrite_row else 0.0
    rows_h = 10 * spec.student_row_pitch_mm
    region_h = title_h + colidx_h + hand_h + rows_h + 5.5
    region = Rect(region_x, header_top, round(region_w, 6), round(region_h, 6))

    matrix_x = region_x + spec.student_region_band_mm
    matrix_w = digits * spec.student_column_pitch_mm
    title_top = header_top
    colidx_top = title_top + title_h
    hand_top = colidx_top + colidx_h
    rows_top = hand_top + hand_h
    rows_bottom = rows_top + rows_h

    column_centers = [round(matrix_x + (i + 0.5) * spec.student_column_pitch_mm, 6)
                      for i in range(digits)]
    row_centers = [round(rows_top + (j + 0.5) * spec.student_row_pitch_mm, 6)
                   for j in range(10)]

    hand_rects: list[Rect] = []
    if handwrite_row:
        for cx in column_centers:
            hand_rects.append(Rect.around(cx, hand_top + hand_h / 2.0,
                                          spec.student_bubble_w_mm, hand_h - 0.4))

    bubbles: list[StudentBubble] = []
    for i, cx in enumerate(column_centers, start=1):
        for row_index, cy in enumerate(row_centers, start=0):
            rect = Rect.around(cx, cy, spec.student_bubble_w_mm, spec.student_bubble_h_mm)
            bubbles.append(StudentBubble(digit_index=i, value=str(row_index),
                                         row_index=row_index, rect=rect))

    markers: list[Marker] = []
    corner_ids: list[str] = []
    # 四角局部标记：位于标题带与底部的左右标记带中，避开矩阵文字
    corner_specs = [
        ("tl", region_x + spec.student_region_band_mm / 2.0, header_top + 1.25),
        ("tr", region_x + region_w - spec.student_region_band_mm / 2.0, header_top + 1.25),
        ("bl", region_x + spec.student_region_band_mm / 2.0, rows_bottom + 1.25),
        ("br", region_x + region_w - spec.student_region_band_mm / 2.0, rows_bottom + 1.25),
    ]
    for tag, cx, cy in corner_specs:
        mid = f"p{page_index}-sid-corner-{tag}"
        rect = Rect.around(cx, cy, spec.student_corner_marker_w_mm,
                           spec.student_corner_marker_h_mm)
        markers.append(Marker(
            id=mid, role="student_id_corner_anchor", rect=rect, page_index=page_index,
            owner_type="student_id", owner_id=f"p{page_index}-sid", subrole="corner",
            search_tolerance_mm=1.0,
        ))
        corner_ids.append(mid)

    row_marker_ids: list[str] = []
    for row_index, cy in enumerate(row_centers):
        for side, cx in (("L", region_x + spec.student_region_band_mm / 2.0),
                         ("R", region_x + region_w - spec.student_region_band_mm / 2.0)):
            mid = f"p{page_index}-sid-{side}-v{row_index}"
            rect = Rect.around(cx, cy, spec.student_row_marker_w_mm,
                               spec.student_row_marker_h_mm)
            markers.append(Marker(
                id=mid, role="student_id_row_anchor", rect=rect, page_index=page_index,
                owner_type="student_id", owner_id=f"p{page_index}-sid",
                side="left" if side == "L" else "right", subrole="digit_row",
                option_index=row_index, search_tolerance_mm=0.8,
            ))
            row_marker_ids.append(mid)

    layout = StudentIdLayout(
        page_index=page_index,
        column_id=column.column_id,
        rect=region,
        digits=digits,
        handwrite_row=handwrite_row,
        column_pitch_mm=spec.student_column_pitch_mm,
        row_pitch_mm=spec.student_row_pitch_mm,
        bubble_w_mm=spec.student_bubble_w_mm,
        bubble_h_mm=spec.student_bubble_h_mm,
        handwrite_rects=hand_rects,
        bubbles=bubbles,
        marker_ids=corner_ids + row_marker_ids,
        corner_marker_ids=corner_ids,
        row_marker_ids=row_marker_ids,
        column_centers=column_centers,
        row_centers=row_centers,
    )
    return layout, markers
