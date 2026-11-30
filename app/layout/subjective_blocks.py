"""主观题题块与共享分隔线布局。边界线即切题依据。"""
from __future__ import annotations

from app.model.project import Project
from app.model.template_spec import ColumnGeom, PaperSpec
from app.model.units import Rect

from .types import BoundaryLayout, Marker, SubjectiveBlockLayout


def boundary_id_for(above_qid: str | None, below_qid: str | None) -> str:
    if above_qid and below_qid:
        return f"b-{above_qid}-{below_qid}"
    if above_qid:
        return f"b-bot-{above_qid}"
    return f"b-top-{below_qid}"


def build_boundary(spec: PaperSpec, *, page_index: int, column: ColumnGeom, y: float,
                   above_qid: str | None, below_qid: str | None,
                   shared: bool, draggable: bool, drag_kind: str) -> tuple[BoundaryLayout, list[Marker]]:
    bid = boundary_id_for(above_qid, below_qid)
    x1 = round(column.rect.x + spec.subjective_side_band_mm, 6)
    x2 = round(column.rect.right - spec.subjective_side_band_mm, 6)
    markers: list[Marker] = []
    ids: list[str] = []
    for side, cx in (("left", column.rect.x + 3.5), ("right", column.rect.right - 3.5)):
        mid = f"{bid}-{'L' if side == 'left' else 'R'}"
        rect = Rect.around(round(cx, 6), y, spec.subjective_boundary_marker_w_mm,
                           spec.subjective_boundary_marker_h_mm)
        markers.append(Marker(
            id=mid, role="subjective_boundary_anchor", rect=rect, page_index=page_index,
            owner_type="boundary", owner_id=bid, side=side, subrole="boundary",
            search_tolerance_mm=1.0,
        ))
        ids.append(mid)
    b = BoundaryLayout(
        id=bid, page_index=page_index, column_id=column.column_id,
        y=round(y, 6), x1=x1, x2=x2, above_question_id=above_qid,
        below_question_id=below_qid, marker_ids=ids, shared=shared,
        draggable=draggable, drag_kind=drag_kind,
    )
    return b, markers


def build_block(project: Project, spec: PaperSpec, *, page_index: int, column: ColumnGeom,
                question, number: int, y: float) -> tuple[SubjectiveBlockLayout, Rect]:
    block_x = round(column.rect.x + spec.subjective_side_band_mm, 6)
    block_w = round(column.rect.w - 2 * spec.subjective_side_band_mm, 6)
    rect = Rect(block_x, round(y, 6), block_w, round(float(question.height_mm), 6))
    header_rect = Rect(rect.x, rect.y, rect.w, spec.subjective_header_height_mm)
    inset = spec.subjective_answer_inset_mm
    answer_roi = Rect(
        round(rect.x + inset, 6),
        round(rect.y + spec.subjective_header_height_mm, 6),
        round(rect.w - 2 * inset, 6),
        round(rect.h - spec.subjective_header_height_mm - 4.0, 6),
    )
    block = SubjectiveBlockLayout(
        question_id=question.id,
        number=number,
        kind=question.kind,
        type_name=question.type_name,
        score=float(question.score),
        page_index=page_index,
        column_id=column.column_id,
        rect=rect,
        header_rect=header_rect,
        answer_roi=answer_roi,
        top_boundary_id="",
        bottom_boundary_id="",
        marker_ids=[],
        drag_boundary_ids=[],
    )
    return block, rect
