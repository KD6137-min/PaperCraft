"""分页与栏位流布局：先排完全部客观题横排，再排主观题题块。

首页左栏使用规范 7.1.3 的纵向预算；其后各栏从栏内顶部开始。
客观题横排与主观题题块均为不可拆分单元，空间不足时整体移到下一栏。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.model.project import Project
from app.model.template_spec import (
    ColumnGeom,
    PageFrame,
    PaperSpec,
    objective_row_height,
    objective_row_width,
    page_frame,
)
from app.model.units import Rect

from .objective_grid import build_objective_row
from .student_id import build_student_id_layout
from .subjective_blocks import build_block, build_boundary
from .types import (
    BoundaryLayout,
    HeaderLayout,
    LayoutResult,
    Marker,
    ObjectiveRowLayout,
    PageLayout,
    SubjectiveBlockLayout,
    ValidationIssue,
)


@dataclass
class _Flow:
    page_index: int
    side: str
    column: ColumnGeom
    y: float


@dataclass
class _ColumnBlocks:
    page_index: int
    column: ColumnGeom
    blocks: list[SubjectiveBlockLayout] = field(default_factory=list)


class _Engine:
    def __init__(self, project: Project):
        self.project = project
        self.spec: PaperSpec = project.paper_spec
        self.capacity = min(20, max(5, project.layout_options.rows_per_line))
        self.pages: list[PageLayout] = []
        self.issues: list[ValidationIssue] = []
        self.number_map = project.question_number_map()
        self.total_pages_hint = 0

    # ---------- 页面 ----------
    def _get_page(self, page_index: int) -> PageLayout:
        while len(self.pages) < page_index:
            idx = len(self.pages) + 1
            frame: PageFrame = page_frame(self.spec, idx)
            page = PageLayout(page_index=idx, frame=frame)
            page.markers.extend(self._global_markers(frame))
            self.pages.append(page)
        return self.pages[page_index - 1]

    def _global_markers(self, frame: PageFrame) -> list[Marker]:
        spec = self.spec
        inset = spec.corner_marker_inset_mm
        size = spec.corner_marker_size_mm
        centers = {
            "tl": (inset, inset),
            "tr": (spec.width_mm - inset, inset),
            "bl": (inset, spec.height_mm - inset),
            "br": (spec.width_mm - inset, spec.height_mm - inset),
        }
        markers: list[Marker] = []
        for tag, (cx, cy) in centers.items():
            markers.append(Marker(
                id=f"p{frame.page_index}-global-{tag}", role="page_corner",
                rect=Rect.around(cx, cy, size, size), page_index=frame.page_index,
                owner_type="page", owner_id=f"p{frame.page_index}", subrole="corner",
                search_tolerance_mm=2.0,
            ))
        markers.append(Marker(
            id=f"p{frame.page_index}-dir", role="page_direction",
            rect=Rect(spec.direction_marker_x_mm, spec.direction_marker_y_mm,
                      spec.direction_marker_w_mm, spec.direction_marker_h_mm),
            page_index=frame.page_index, owner_type="page",
            owner_id=f"p{frame.page_index}", subrole="direction",
            search_tolerance_mm=1.5,
        ))
        return markers

    # ---------- 首页头部 ----------
    def _header(self) -> HeaderLayout:
        page = self._get_page(1)
        left = page.frame.column("L")
        spec = self.spec
        inner = left.inner_rect
        top = spec.header_top_mm
        student, student_markers = build_student_id_layout(
            spec, page_index=1, column=left, digits=self.project.student_digits,
            handwrite_row=self.project.student_handwrite_row, header_top=top,
        )
        page.markers.extend(student_markers)
        info_w = student.rect.x - spec.student_info_gap_mm - inner.x
        info_rect = Rect(round(inner.x, 6), top, round(max(0.0, info_w), 6),
                         spec.header_band_height_mm)
        if info_w < spec.student_min_info_width_mm:
            self.issues.append(ValidationIssue(
                "error", "student_id_too_wide",
                f"学号位数 {self.project.student_digits} 位使考试信息区宽度仅 {info_w:.1f} mm，"
                f"低于最小 {spec.student_min_info_width_mm:.1f} mm；请减少学号位数或加宽纸张。",
                page_index=1,
            ))
        y = top + spec.header_band_height_mm + spec.block_gap_mm
        score_rect: Rect | None = None
        if self.project.show_score_table:
            score_rect = Rect(inner.x, round(y, 6), inner.w, spec.score_table_height_mm)
            y = score_rect.bottom + spec.block_gap_mm
        title_rect = Rect(inner.x, round(y, 6), inner.w, spec.title_height_mm)
        y = title_rect.bottom + 3.0
        obj_header_rect = Rect(inner.x, round(y, 6), inner.w, spec.objective_header_height_mm)
        y = obj_header_rect.bottom + 3.0
        return HeaderLayout(
            rect=Rect(inner.x, top, inner.w, spec.header_band_height_mm),
            info_rect=info_rect, student=student, score_table_rect=score_rect,
            title_rect=title_rect, objective_header_rect=obj_header_rect,
            rows_start_y=round(y, 6),
        )

    # ---------- 主流程 ----------
    def build(self) -> LayoutResult:
        project = self.project
        page1 = self._get_page(1)
        header = self._header()
        page1.header = header

        flow = _Flow(1, "L", page1.frame.column("L"), header.rows_start_y)
        column_blocks: dict[str, _ColumnBlocks] = {}
        objective_in_column = False
        row_serial = 0

        # 客观题按题型段分块；每段独立成排，横排不混用选项数
        for section in project.objective_sections:
            count = section.count
            if count == 0:
                continue
            option_count = section.option_count
            row_h = objective_row_height(self.spec, option_count)
            capacity = self.capacity
            row_w = objective_row_width(self.spec, capacity)
            if row_w > flow.column.inner_rect.w + 1e-6:
                self.issues.append(ValidationIssue(
                    "error", "objective_row_too_wide",
                    f"每排 {capacity} 题的横排宽 {row_w:.1f} mm，超过栏内可用宽度 "
                    f"{flow.column.inner_rect.w:.1f} mm；请降低每排题数或调整纸张。",
                    page_index=1,
                ))
            for start in range(0, count, capacity):
                chunk = section.question_ids[start:start + capacity]
                if flow.y + row_h > flow.column.content_bottom + 1e-6:
                    flow = self._advance(flow)
                    objective_in_column = False
                row_serial += 1
                row_id = f"row-{row_serial:02d}"
                questions = [(qid, self.number_map[qid], section.kind,
                              section.score_per_question) for qid in chunk]
                row_layout, q_layouts, markers = build_objective_row(
                    self.spec, page_index=flow.page_index, column=flow.column,
                    row_id=row_id, y0=flow.y, capacity=capacity,
                    questions=questions, option_labels=section.option_labels,
                )
                page = self._get_page(flow.page_index)
                page.objective_rows.append(row_layout)
                page.objective_questions.extend(q_layouts)
                page.markers.extend(markers)
                flow.y = row_layout.rect.bottom
                objective_in_column = True

        numbered = project.numbered_subjective()
        if numbered:
            if (flow.page_index == 1 and flow.side == "L"
                    and not project.layout_options.first_page_subjective_slack):
                flow = self._advance(flow)
                objective_in_column = False
            if objective_in_column:
                flow.y += self.spec.objective_subjective_gap_mm
                if flow.y + min((q.height_mm for _, q in numbered), default=0.0) > \
                        flow.column.content_bottom + 1e-6:
                    flow = self._advance(flow)
                    objective_in_column = False

        for number, q in numbered:
            h = float(q.height_mm)
            capacity_mm = flow.column.content_bottom - flow.column.rect.y - 2.0
            if h > capacity_mm + 1e-6:
                self.issues.append(ValidationIssue(
                    "error", "subjective_block_too_tall",
                    f"第 {number} 题高度 {h:.1f} mm，超过整栏可用高度 {capacity_mm:.1f} mm，"
                    "无法放入一栏；请降低题高或改用续答功能。",
                    page_index=flow.page_index, question_id=q.id,
                ))
            if flow.y + h > flow.column.content_bottom + 1e-6:
                flow = self._advance(flow)
                objective_in_column = False
            block, _ = build_block(project, self.spec, page_index=flow.page_index,
                                   column=flow.column, question=q, number=number, y=flow.y)
            page = self._get_page(flow.page_index)
            page.subjective_blocks.append(block)
            column_blocks.setdefault(flow.column.column_id, _ColumnBlocks(
                flow.page_index, flow.column)).blocks.append(block)
            flow.y = block.rect.bottom

        # 为已放置主观题的每一栏生成边界与左右标记
        for col_blocks in column_blocks.values():
            self._finalize_column(col_blocks)

        # 页脚与总页数
        total = len(self.pages)
        for page in self.pages:
            page.footer_text = f"第 {page.page_index} 页，共 {total} 页"

        result = LayoutResult(project=project, pages=self.pages,
                              layout_revision=project.revision, issues=self.issues)
        return result.finalize()

    def _advance(self, flow: _Flow) -> _Flow:
        if flow.side == "L":
            page = self._get_page(flow.page_index)
            col = page.frame.column("R")
            return _Flow(flow.page_index, "R", col, col.content_top)
        page = self._get_page(flow.page_index + 1)
        col = page.frame.column("L")
        return _Flow(flow.page_index + 1, "L", col, col.content_top)

    def _finalize_column(self, col_blocks: _ColumnBlocks) -> None:
        page = self._get_page(col_blocks.page_index)
        blocks = col_blocks.blocks
        if not blocks:
            return
        col = col_blocks.column
        top_by_bottom: dict[tuple[str, float], BoundaryLayout] = {}
        boundaries: list[BoundaryLayout] = []
        markers: list[Marker] = []

        def make(above: str | None, below: str | None, y: float, shared: bool,
                 draggable: bool, drag_kind: str) -> BoundaryLayout:
            b, ms = build_boundary(
                self.spec, page_index=page.page_index, column=col, y=y,
                above_qid=above, below_qid=below, shared=shared,
                draggable=draggable, drag_kind=drag_kind,
            )
            boundaries.append(b)
            markers.extend(ms)
            return b

        for index, block in enumerate(blocks):
            key = (block.column_id, round(block.rect.y, 6))
            top = top_by_bottom.get(key)
            if top is None:
                is_shared = index > 0 and abs(blocks[index - 1].rect.bottom - block.rect.y) < 1e-6
                top = make(blocks[index - 1].question_id if is_shared else None,
                           block.question_id, block.rect.y,
                           shared=is_shared, draggable=is_shared,
                           drag_kind="shared" if is_shared else "")
                if is_shared:
                    top_by_bottom[(block.column_id, round(block.rect.y, 6))] = top
            else:
                top.below_question_id = block.question_id
                top.shared = True
                top.draggable = True
                top.drag_kind = "shared"
            bottom = make(block.question_id, None, block.rect.bottom,
                          shared=False, draggable=(index == len(blocks) - 1),
                          drag_kind="last_bottom" if index == len(blocks) - 1 else "")
            top_by_bottom[(block.column_id, round(block.rect.bottom, 6))] = bottom
            block.top_boundary_id = top.id
            block.bottom_boundary_id = bottom.id
            block.marker_ids = list(top.marker_ids) + list(bottom.marker_ids)
            block.drag_boundary_ids = [b.id for b in (top, bottom) if b.draggable]

        page.boundaries.extend(boundaries)
        page.markers.extend(markers)


def build_raw_layout(project: Project) -> LayoutResult:
    """构建布局但不执行校验；engine.build_layout 会追加验证结果。"""
    return _Engine(project).build()
