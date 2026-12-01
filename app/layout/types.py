"""布局结果数据结构。预览、PDF 与清单三者共享同一份 LayoutResult。"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from app.model.project import Project
from app.model.template_spec import PageFrame
from app.model.units import Rect, center_dict


@dataclass
class Marker:
    id: str
    role: str
    rect: Rect
    page_index: int
    owner_type: str           # page / objective_row / objective_question / boundary / student_id
    owner_id: str
    side: str = ""            # left / right / ""
    subrole: str = ""         # corner / direction / top / option / bottom ...
    option_index: int | None = None
    search_tolerance_mm: float = 1.0
    shape: str = "rect"

    @property
    def center(self) -> tuple[float, float]:
        return self.rect.center

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "id": self.id,
            "role": self.role,
            "shape": self.shape,
            "page_index": self.page_index,
            "owner_type": self.owner_type,
            "owner_id": self.owner_id,
            "rect": self.rect.to_dict(),
            "center": center_dict(self.rect),
            "search_tolerance_mm": self.search_tolerance_mm,
        }
        if self.side:
            d["side"] = self.side
        if self.subrole:
            d["subrole"] = self.subrole
        if self.option_index is not None:
            d["option_index"] = self.option_index
        return d


@dataclass
class Bubble:
    question_id: str
    value: str
    rect: Rect
    option_index: int

    @property
    def center(self) -> tuple[float, float]:
        return self.rect.center

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "option_index": self.option_index,
            "rect": self.rect.to_dict(),
            "center": center_dict(self.rect),
        }


@dataclass
class SectionHeaderLayout:
    id: str
    page_index: int
    column_id: str
    rect: Rect
    major_index: int
    major_label: str
    name: str
    category: str
    text: str
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "page_index": self.page_index,
            "column_id": self.column_id,
            "rect": self.rect.to_dict(),
            "major_index": self.major_index,
            "major_label": self.major_label,
            "name": self.name,
            "category": self.category,
            "text": self.text,
            "note": self.note,
        }


@dataclass
class ObjectiveQuestionLayout:
    question_id: str
    number: int
    kind: str
    type_name: str
    score: float
    page_index: int
    column_id: str
    row_id: str
    question_rect: Rect
    number_center: tuple[float, float]
    marker_ids: list[str]
    bubbles: list[Bubble]
    major_index: int = 1
    major_label: str = "一"
    minor_number: int = 1
    section_id: str = ""

    @property
    def marker_rects(self) -> list[Rect]:
        return []

    def to_dict(self) -> dict[str, Any]:
        return {
            "question_id": self.question_id,
            "number": self.number,
            "type": self.type_name,
            "kind": self.kind,
            "score": self.score,
            "page_index": self.page_index,
            "column_id": self.column_id,
            "row_id": self.row_id,
            "major_index": self.major_index,
            "major_label": self.major_label,
            "minor_number": self.minor_number,
            "section_id": self.section_id,
            "question_rect": self.question_rect.to_dict(),
            "marker_ids": list(self.marker_ids),
            "bubbles": [b.to_dict() for b in self.bubbles],
        }


@dataclass
class ObjectiveRowLayout:
    id: str
    page_index: int
    column_id: str
    rect: Rect
    option_labels: list[str]
    option_center_y: list[float]
    question_ids: list[str]
    marker_ids: list[str]
    top_marker_ids: list[str]
    bottom_marker_ids: list[str]
    option_marker_ids: list[list[str]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "page_index": self.page_index,
            "column_id": self.column_id,
            "rect": self.rect.to_dict(),
            "option_labels": list(self.option_labels),
            "option_center_y": list(self.option_center_y),
            "question_ids": list(self.question_ids),
            "marker_ids": list(self.marker_ids),
            "top_marker_ids": list(self.top_marker_ids),
            "bottom_marker_ids": list(self.bottom_marker_ids),
            "option_marker_ids": [list(v) for v in self.option_marker_ids],
        }


@dataclass
class BoundaryLayout:
    id: str
    page_index: int
    column_id: str
    y: float
    x1: float
    x2: float
    above_question_id: str | None
    below_question_id: str | None
    marker_ids: list[str]
    shared: bool = False
    draggable: bool = False
    drag_kind: str = ""   # "shared" / "last_bottom" / ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "page_index": self.page_index,
            "column_id": self.column_id,
            "y": round(self.y, 6),
            "segments": [{"x1": round(self.x1, 6), "y1": round(self.y, 6),
                          "x2": round(self.x2, 6), "y2": round(self.y, 6)}],
            "above_question_id": self.above_question_id,
            "below_question_id": self.below_question_id,
            "marker_ids": list(self.marker_ids),
            "shared": self.shared,
        }


@dataclass
class SubjectiveBlockLayout:
    question_id: str
    number: int
    kind: str
    type_name: str
    score: float
    page_index: int
    column_id: str
    rect: Rect
    header_rect: Rect
    answer_roi: Rect
    top_boundary_id: str
    bottom_boundary_id: str
    marker_ids: list[str]
    drag_boundary_ids: list[str]
    major_index: int = 1
    major_label: str = "一"
    minor_number: int = 1
    section_id: str = ""
    stem_image_rect: Rect | None = None
    has_stem_image: bool = False

    def to_dict(self) -> dict[str, Any]:
        d = {
            "question_id": self.question_id,
            "number": self.number,
            "type": self.type_name,
            "kind": self.kind,
            "score": self.score,
            "page_index": self.page_index,
            "column_id": self.column_id,
            "major_index": self.major_index,
            "major_label": self.major_label,
            "minor_number": self.minor_number,
            "section_id": self.section_id,
            "question_rect": self.rect.to_dict(),
            "header_rect": self.header_rect.to_dict(),
            "answer_roi": self.answer_roi.to_dict(),
            "top_boundary_id": self.top_boundary_id,
            "bottom_boundary_id": self.bottom_boundary_id,
            "marker_ids": list(self.marker_ids),
            "has_stem_image": self.has_stem_image,
        }
        if self.stem_image_rect is not None:
            d["stem_image_rect"] = self.stem_image_rect.to_dict()
        return d


@dataclass
class StudentBubble:
    digit_index: int          # 1..N
    value: str                # "0".."9"
    row_index: int
    rect: Rect

    @property
    def center(self) -> tuple[float, float]:
        return self.rect.center

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "digit_index": self.digit_index,
            "row_index": self.row_index,
            "rect": self.rect.to_dict(),
            "center": center_dict(self.rect),
        }


@dataclass
class StudentIdLayout:
    page_index: int
    column_id: str
    rect: Rect
    digits: int
    handwrite_row: bool
    column_pitch_mm: float
    row_pitch_mm: float
    bubble_w_mm: float
    bubble_h_mm: float
    handwrite_rects: list[Rect]
    bubbles: list[StudentBubble]
    marker_ids: list[str]
    corner_marker_ids: list[str]
    row_marker_ids: list[str]
    column_centers: list[float]
    row_centers: list[float]

    def to_dict(self) -> dict[str, Any]:
        return {
            "page_index": self.page_index,
            "column_id": self.column_id,
            "rect": self.rect.to_dict(),
            "digits": self.digits,
            "handwrite_row": self.handwrite_row,
            "column_pitch_mm": self.column_pitch_mm,
            "row_pitch_mm": self.row_pitch_mm,
            "bubble_size_mm": [self.bubble_w_mm, self.bubble_h_mm],
            "column_centers": [round(v, 6) for v in self.column_centers],
            "row_centers": [round(v, 6) for v in self.row_centers],
            "handwrite_rects": [r.to_dict() for r in self.handwrite_rects],
            "bubbles": [b.to_dict() for b in self.bubbles],
            "marker_ids": list(self.marker_ids),
            "corner_marker_ids": list(self.corner_marker_ids),
            "row_marker_ids": list(self.row_marker_ids),
        }


@dataclass
class HeaderLayout:
    rect: Rect
    info_rect: Rect
    student: StudentIdLayout
    score_table_rect: Rect | None
    note_rect: Rect
    title_rect: Rect
    objective_header_rect: Rect
    rows_start_y: float


@dataclass
class PageLayout:
    page_index: int
    frame: PageFrame
    markers: list[Marker] = field(default_factory=list)
    objective_rows: list[ObjectiveRowLayout] = field(default_factory=list)
    objective_questions: list[ObjectiveQuestionLayout] = field(default_factory=list)
    subjective_blocks: list[SubjectiveBlockLayout] = field(default_factory=list)
    boundaries: list[BoundaryLayout] = field(default_factory=list)
    section_headers: list[SectionHeaderLayout] = field(default_factory=list)
    header: HeaderLayout | None = None
    footer_text: str = ""
    blank: bool = False

    def marker(self, marker_id: str) -> Marker:
        for m in self.markers:
            if m.id == marker_id:
                return m
        raise KeyError(marker_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "page_index": self.page_index,
            "width_mm": self.frame.width_mm,
            "height_mm": self.frame.height_mm,
            "page_frame": self.frame.frame_rect.to_dict(),
            "divider": {"x": self.frame.divider_x,
                        "y1": self.frame.frame_rect.y,
                        "y2": self.frame.frame_rect.bottom},
            "seal": {
                "side": self.frame.seal_side,
                "line_x": self.frame.seal_line_x,
                "region": {
                    "x": 0.0 if self.frame.seal_side == "left" else self.frame.frame_rect.right,
                    "y": self.frame.frame_rect.y,
                    "w": self.frame.frame_rect.x if self.frame.seal_side == "left"
                    else self.frame.width_mm - self.frame.frame_rect.right,
                    "h": self.frame.frame_rect.h,
                },
            },
            "columns": [{"column_id": c.column_id, "side": c.side, "rect": c.rect.to_dict()}
                        for c in self.frame.columns],
            "markers": [m.to_dict() for m in self.markers],
            "objective_rows": [r.to_dict() for r in self.objective_rows],
            "objective_questions": [q.to_dict() for q in self.objective_questions],
            "subjective_blocks": [b.to_dict() for b in self.subjective_blocks],
            "boundaries": [b.to_dict() for b in self.boundaries],
            "section_headers": [h.to_dict() for h in self.section_headers],
            "student_id_region": self.header.student.to_dict() if self.header else None,
            "footer": self.footer_text,
            "blank": self.blank,
        }


@dataclass
class ValidationIssue:
    severity: str      # "error" / "warning"
    code: str
    message: str
    page_index: int | None = None
    question_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d = {"severity": self.severity, "code": self.code, "message": self.message}
        if self.page_index is not None:
            d["page_index"] = self.page_index
        if self.question_id is not None:
            d["question_id"] = self.question_id
        return d


@dataclass
class LayoutResult:
    project: Project
    pages: list[PageLayout]
    layout_revision: int
    layout_hash: str = ""
    issues: list[ValidationIssue] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def errors(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def objective_question_count(self) -> int:
        return sum(len(p.objective_questions) for p in self.pages)

    def marker_index(self) -> dict[str, Marker]:
        return {m.id: m for p in self.pages for m in p.markers}

    def question_layout(self, question_id: str):
        for p in self.pages:
            for q in p.objective_questions:
                if q.question_id == question_id:
                    return q
            for b in p.subjective_blocks:
                if b.question_id == question_id:
                    return b
        return None

    def boundary_layout(self, boundary_id: str) -> BoundaryLayout | None:
        for p in self.pages:
            for b in p.boundaries:
                if b.id == boundary_id:
                    return b
        return None

    def page_layout(self, page_index: int) -> PageLayout:
        return self.pages[page_index - 1]

    def canonical_layout(self) -> dict[str, Any]:
        """用于 layout hash 的几何规范形式；不包含 PDF 哈希、路径、时间戳或 UI 状态。"""
        return {
            "template_id": self.project.template_id,
            "schema_version": self.project.schema_version,
            "paper_spec": {
                "width_mm": round(self.project.paper_spec.width_mm, 6),
                "height_mm": round(self.project.paper_spec.height_mm, 6),
                "seal_width_mm": round(self.project.paper_spec.seal_width_mm, 6),
                "rows_per_line": self.project.layout_options.rows_per_line,
            },
            "pages": [p.to_dict() for p in self.pages],
            "total_score": round(self.project.total_score, 6),
            "target_total_score": round(self.project.target_total_score, 6),
        }

    def compute_hash(self) -> str:
        payload = json.dumps(self.canonical_layout(), ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def finalize(self) -> "LayoutResult":
        self.layout_hash = self.compute_hash()
        counts = {
            "page_count": self.page_count,
            "objective_questions": sum(len(p.objective_questions) for p in self.pages),
            "subjective_questions": sum(len(p.subjective_blocks) for p in self.pages),
            "objective_bubbles": sum(len(q.bubbles) for p in self.pages for q in p.objective_questions),
            "objective_question_anchors": sum(
                len(q.marker_ids) for p in self.pages for q in p.objective_questions),
            "objective_row_anchors": sum(len(r.marker_ids) for p in self.pages for r in p.objective_rows),
            "objective_rows": sum(len(p.objective_rows) for p in self.pages),
            "page_corner_markers": sum(1 for p in self.pages for m in p.markers if m.role == "page_corner"),
            "page_direction_markers": sum(1 for p in self.pages for m in p.markers if m.role == "page_direction"),
            "student_id_rois": sum(len(p.header.student.bubbles) for p in self.pages if p.header),
            "student_id_markers": sum(
                len(m.marker_ids) for p in self.pages if p.header for m in [p.header.student]),
            "subjective_boundary_markers": sum(
                1 for p in self.pages for m in p.markers if m.role == "subjective_boundary_anchor"),
            "subjective_boundaries": sum(len(p.boundaries) for p in self.pages),
            "markers_total": sum(len(p.markers) for p in self.pages),
            "total_score": round(self.project.total_score, 6),
        }
        self.counts = counts
        return self

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "layout_revision": self.layout_revision,
            "layout_hash": self.layout_hash,
            "page_count": self.page_count,
            "counts": dict(self.counts),
            "errors": [i.to_dict() for i in self.errors],
            "warnings": [i.to_dict() for i in self.warnings],
        }
