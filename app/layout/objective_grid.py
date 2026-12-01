"""客观题高密度填涂区：20 题/横排（4 组 × 5 题），题号在上、选项竖排。"""
from __future__ import annotations

from app.model.template_spec import (
    ColumnGeom,
    PaperSpec,
    objective_option_centers,
    objective_question_center_x,
    objective_row_height,
    objective_row_origin_x,
    objective_row_width,
)
from app.model.units import Rect

from .types import Bubble, Marker, ObjectiveQuestionLayout, ObjectiveRowLayout


def row_geometry(spec: PaperSpec, column: ColumnGeom, capacity: int, y0: float) -> tuple[float, float, float]:
    x0 = objective_row_origin_x(column, spec, capacity)
    width = objective_row_width(spec, capacity)
    return x0, width, round(y0, 6)


def build_objective_row(
    spec: PaperSpec,
    *,
    page_index: int,
    column: ColumnGeom,
    row_id: str,
    y0: float,
    capacity: int,
    questions: list[tuple[str, int, str, float, int, int, str, str]],
    option_labels: list[str],
) -> tuple[ObjectiveRowLayout, list[ObjectiveQuestionLayout], list[Marker]]:
    """questions: [(qid, global_number, kind, score, minor, major_index, major_label, section_id)]"""
    x0, row_w, y0 = row_geometry(spec, column, capacity, y0)
    option_count = len(option_labels)
    row_h = objective_row_height(spec, option_count)
    row_rect = Rect(x0, y0, round(row_w, 6), round(row_h, 6))
    option_centers = objective_option_centers(spec, y0, option_count)
    number_y = round(y0 + spec.objective_number_center_y_mm, 6)

    markers: list[Marker] = []
    row_markers: list[Marker] = []

    def add_row_marker(side_tag: str, side: str, x: float, y: float, subrole: str,
                       index: int | None = None) -> str:
        suffix = {"top": "top", "bottom": "bot"}.get(subrole, f"opt{index}")
        mid = f"{row_id}-{side_tag}-{suffix}"
        rect = Rect.around(x, y, spec.objective_row_anchor_w_mm,
                           spec.objective_row_anchor_h_mm)
        m = Marker(
            id=mid, role="objective_row_anchor", rect=rect, page_index=page_index,
            owner_type="objective_row", owner_id=row_id,
            side="left" if side_tag == "L" else "right", subrole=subrole,
            option_index=index, search_tolerance_mm=1.0,
        )
        row_markers.append(m)
        return mid

    left_x = round(x0 + spec.objective_side_band_center_offset_mm, 6)
    right_x = round(x0 + row_w - spec.objective_side_band_center_offset_mm, 6)
    top_left = add_row_marker("L", "L", left_x, round(y0 + 1.5, 6), "top")
    top_right = add_row_marker("R", "R", right_x, round(y0 + 1.5, 6), "top")
    option_marker_ids: list[list[str]] = []
    for j, cy in enumerate(option_centers):
        ids = [add_row_marker("L", "L", left_x, cy, "option", j),
               add_row_marker("R", "R", right_x, cy, "option", j)]
        option_marker_ids.append(ids)
    bottom_y = round(y0 + row_h - 1.0, 6)
    bottom_left = add_row_marker("L", "L", left_x, bottom_y, "bottom")
    bottom_right = add_row_marker("R", "R", right_x, bottom_y, "bottom")
    markers.extend(row_markers)

    q_layouts: list[ObjectiveQuestionLayout] = []
    for c, (qid, number, kind, score, minor, major_index, major_label, section_id) in enumerate(questions):
        xc = objective_question_center_x(spec, x0, c)
        q_rect = Rect(round(xc - spec.objective_slot_width_mm / 2.0, 6), y0,
                      spec.objective_slot_width_mm, row_h)
        q_markers: list[Marker] = []
        for side, dx in (("left", -spec.objective_q_anchor_dx_mm),
                         ("right", spec.objective_q_anchor_dx_mm)):
            mid = f"{qid}-{side}"
            rect = Rect.around(round(xc + dx, 6),
                               round(y0 + spec.objective_q_anchor_y_mm, 6),
                               spec.objective_q_anchor_w_mm,
                               spec.objective_q_anchor_h_mm)
            m = Marker(
                id=mid, role="objective_question_anchor", rect=rect,
                page_index=page_index, owner_type="objective_question", owner_id=qid,
                side=side, subrole="question_column", search_tolerance_mm=0.8,
            )
            q_markers.append(m)
        bubbles = [
            Bubble(question_id=qid, value=label, option_index=j,
                   rect=Rect.around(xc, cy, spec.objective_bubble_w_mm,
                                    spec.objective_bubble_h_mm))
            for j, (label, cy) in enumerate(zip(option_labels, option_centers))
        ]
        markers.extend(q_markers)
        q_layouts.append(ObjectiveQuestionLayout(
            question_id=qid, number=number, kind=kind,
            type_name={"single": "single_choice", "multi": "multi_choice",
                       "judge": "true_false"}.get(kind, kind),
            score=float(score), page_index=page_index, column_id=column.column_id,
            row_id=row_id, question_rect=q_rect, number_center=(xc, number_y),
            marker_ids=[m.id for m in q_markers], bubbles=bubbles,
            major_index=major_index, major_label=major_label,
            minor_number=minor, section_id=section_id,
        ))

    row_layout = ObjectiveRowLayout(
        id=row_id, page_index=page_index, column_id=column.column_id, rect=row_rect,
        option_labels=list(option_labels),
        option_center_y=option_centers,
        question_ids=[q[0] for q in questions],
        marker_ids=[m.id for m in row_markers],
        top_marker_ids=[top_left, top_right],
        bottom_marker_ids=[bottom_left, bottom_right],
        option_marker_ids=option_marker_ids,
    )
    return row_layout, q_layouts, markers
