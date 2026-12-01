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
    SectionHeaderLayout,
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
            title_rect=title_rect,
            objective_header_rect=obj_header_rect, rows_start_y=round(y, 6),
        )

    # ---------- 主流程 ----------
    def build(self) -> LayoutResult:
        project = self.project
        page1 = self._get_page(1)
        header = self._header()
        page1.header = header

        flow = _Flow(1, "L", page1.frame.column("L"), header.rows_start_y)
        column_blocks: dict[str, _ColumnBlocks] = {}
        self.page_content: set[int] = set()
        objective_in_column = False
        row_serial = 0
        majors = project.major_sections()
        major_map = project.major_index_map()
        objective_majors = [m for m in majors if m.category == "objective"]
        subjective_majors = [m for m in majors if m.category == "subjective"]

        # ---------------- 客观题：固定首页左半栏，绝不进入右栏 ----------------
        first_obj_header = False
        objective_overflow = False
        for major in objective_majors:
            if objective_overflow:
                break
            section = project.section(major.kind)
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
            show_header = 7.0
            gap = 2.0
            if (not first_obj_header and flow.page_index == 1 and flow.side == "L"
                    and abs(flow.y - header.rows_start_y) < 1e-6):
                header_rect = header.objective_header_rect
                self._add_section_header(flow, header_rect, major)
                first_obj_header = True
            else:
                if flow.y > flow.column.content_top + 1e-6:
                    flow.y += 2.0
                if flow.y + show_header + gap + row_h > flow.column.content_bottom + 1e-6:
                    self.issues.append(ValidationIssue(
                        "error", "objective_overflow",
                        "客观题固定放在首页左半栏；当前题量/题型题头超过左半栏容量，"
                        "不再排入右栏。请减少客观题数量或降低每排题数。",
                        page_index=1,
                    ))
                    objective_overflow = True
                    break
                header_rect = Rect(flow.column.rect.x + 2.0, round(flow.y, 6),
                                   round(flow.column.rect.w - 4.0, 6), show_header)
                self._add_section_header(flow, header_rect, major)
                flow.y = header_rect.bottom + gap

            ids = section.question_ids
            for start in range(0, len(ids), capacity):
                chunk = ids[start:start + capacity]
                if flow.y + row_h > flow.column.content_bottom + 1e-6:
                    self.issues.append(ValidationIssue(
                        "error", "objective_overflow",
                        "客观题固定放在首页左半栏；题量超过左半栏可容纳的横排数，"
                        "不再排入右栏。请减少客观题数量。",
                        page_index=1,
                    ))
                    objective_overflow = True
                    break
                row_serial += 1
                row_id = f"row-{row_serial:02d}"
                questions = []
                for offset, qid in enumerate(chunk):
                    m, minor = major_map[qid]
                    questions.append((qid, self.number_map[qid], section.kind,
                                      section.score_per_question, minor,
                                      m.major_index, m.major_label, f"sec-{m.kind}"))
                row_layout, q_layouts, markers = build_objective_row(
                    self.spec, page_index=flow.page_index, column=flow.column,
                    row_id=row_id, y0=flow.y, capacity=capacity,
                    questions=questions, option_labels=section.option_labels,
                )
                page = self._get_page(flow.page_index)
                page.objective_rows.append(row_layout)
                page.objective_questions.extend(q_layouts)
                page.markers.extend(markers)
                self.page_content.add(flow.page_index)
                flow.y = row_layout.rect.bottom
                objective_in_column = True
            if objective_overflow:
                break

        # ---------------- 主观题：首页左栏只放客观题 ----------------
        if subjective_majors:
            if flow.page_index == 1 and flow.side == "L":
                flow = self._advance(flow)  # 第一道主观题必在右半页或以后
                objective_in_column = False
            if objective_in_column:
                flow.y += self.spec.objective_subjective_gap_mm

        for major in subjective_majors:
            q_by_id = {q.id: q for q in project.subjective_questions}
            qs = [q_by_id[qid] for qid in major.question_ids if qid in q_by_id]
            if not qs:
                continue
            first = qs[0]
            if first.start_new_page:
                flow = self._force_new_page(flow)
            header_h = 7.0
            gap = 2.0
            if flow.y > flow.column.content_top + 1e-6:
                flow.y += 2.0
            if flow.y + header_h + gap + first.height_mm > flow.column.content_bottom + 1e-6:
                flow = self._advance(flow)
                if first.start_new_page:
                    flow = self._force_new_page(flow)
            header_rect = Rect(flow.column.rect.x + 2.0, round(flow.y, 6),
                               round(flow.column.rect.w - 4.0, 6), header_h)
            self._add_section_header(flow, header_rect, major)
            flow.y = header_rect.bottom + gap
            for index, q in enumerate(qs):
                if q.start_new_page and index > 0:
                    flow = self._force_new_page(flow)
                h = float(q.height_mm)
                capacity_mm = flow.column.content_bottom - flow.column.rect.y - 2.0
                if h > capacity_mm + 1e-6:
                    self.issues.append(ValidationIssue(
                        "error", "subjective_block_too_tall",
                        f"第{major.major_label}{major.minor_numbers[q.id]}题高度 "
                        f"{h:.1f} mm，超过整栏可用高度 {capacity_mm:.1f} mm，无法放入一栏；"
                        "请降低题高或改用续答功能。",
                        page_index=flow.page_index, question_id=q.id,
                    ))
                if flow.y + h > flow.column.content_bottom + 1e-6:
                    flow = self._advance(flow)
                block, _ = build_block(
                    self.project, self.spec, page_index=flow.page_index, column=flow.column,
                    question=q, number=self.number_map[q.id], y=flow.y,
                    major_index=major.major_index, major_label=major.major_label,
                    minor_number=major.minor_numbers[q.id], section_id=f"sec-{major.kind}",
                )
                page = self._get_page(flow.page_index)
                page.subjective_blocks.append(block)
                column_blocks.setdefault(flow.column.column_id, _ColumnBlocks(
                    flow.page_index, flow.column)).blocks.append(block)
                self.page_content.add(flow.page_index)
                flow.y = block.rect.bottom

        for col_blocks in column_blocks.values():
            self._finalize_column(col_blocks)

        # 显式空白答题页（教师主动新增，用于续写或版面需要）
        for _ in range(max(0, min(10, int(project.blank_pages)))):
            page = self._get_page(len(self.pages) + 1)
            page.blank = True

        total = len(self.pages)
        for page in self.pages:
            page.footer_text = f"第 {page.page_index} 页，共 {total} 页"

        result = LayoutResult(project=project, pages=self.pages,
                              layout_revision=project.revision, issues=self.issues)
        return result.finalize()

    def _add_section_header(self, flow: _Flow, rect: Rect, major) -> None:
        if major.category == "objective":
            text = f"{major.major_label}、{major.name}（每题 {major.score_per_question:g} 分，共 {major.subtotal:g} 分）"
            note = "请用2B铅笔填涂"
        else:
            text = (f"{major.major_label}、{major.name}"
                    f"（请在答题卡上作答，试卷上作答不得分）（{major.subtotal:g} 分）")
            note = ""
        page = self._get_page(flow.page_index)
        page.section_headers.append(SectionHeaderLayout(
            id=f"sec-p{flow.page_index}-{major.major_index}-{major.kind}",
            page_index=flow.page_index, column_id=flow.column.column_id,
            rect=rect, major_index=major.major_index, major_label=major.major_label,
            name=major.name, category=major.category, text=text, note=note,
        ))

    def _force_new_page(self, flow: _Flow) -> _Flow:
        """把后续内容强制放到下一页左栏；若当前页尚无任何内容则避免制造空白页。"""
        if flow.side == "L" and abs(flow.y - flow.column.content_top) < 1e-6 \
                and flow.page_index not in self.page_content:
            return flow
        page = self._get_page(flow.page_index + 1)
        col = page.frame.column("L")
        return _Flow(flow.page_index + 1, "L", col, col.content_top)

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
                # 共享边界现在属于下一题顶部：定位块从“上题底部”移到“下题内部”
                for m in markers:
                    if m.owner_id == top.id:
                        m.rect = Rect.around(m.rect.cx, round(top.y + 2.75, 6),
                                             m.rect.w, m.rect.h)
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
