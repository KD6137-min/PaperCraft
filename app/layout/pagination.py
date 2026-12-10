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
        self.objective_end: dict[tuple[int, str], float] = {}
        objective_in_column = False
        row_serial = 0
        majors = project.major_sections()
        major_map = project.major_index_map()
        objective_majors = [m for m in majors if m.category == "objective"]
        subjective_majors = [m for m in majors if m.category == "subjective"]

        # ---------------- 客观题：允许首页右栏及后续页 ----------------
        first_obj_header = False
        for major in objective_majors:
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
                    flow = self._advance(flow)
                    objective_in_column = False
                header_rect = Rect(flow.column.rect.x + 2.0, round(flow.y, 6),
                                   round(flow.column.rect.w - 4.0, 6), show_header)
                self._add_section_header(flow, header_rect, major)
                flow.y = header_rect.bottom + gap

            ids = section.question_ids
            for start in range(0, len(ids), capacity):
                chunk = ids[start:start + capacity]
                if flow.y + row_h > flow.column.content_bottom + 1e-6:
                    flow = self._advance(flow)
                    objective_in_column = False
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
                self.objective_end[(flow.page_index, flow.side)] = flow.y

        # ---------------- 主观题：自动排版或手动页/栏锚点 ----------------
        if project.has_manual_slots():
            self._place_manual_subjective(subjective_majors, column_blocks, header)
        else:
            if subjective_majors:
                if flow.page_index == 1 and flow.side == "L":
                    flow = self._advance(flow)  # 自动排版：第一道主观题在右半页或以后
                    objective_in_column = False
                if objective_in_column:
                    flow.y += self.spec.objective_subjective_gap_mm
            self._place_auto_subjective(flow, subjective_majors, column_blocks)

        # 栏末题撑满到页框下沿
        self._stretch_last_blocks(column_blocks)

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

    def _manual_base_y(self, header: HeaderLayout) -> dict[tuple[int, str], float]:
        base: dict[tuple[int, str], float] = {}
        for page in self.pages:
            for col in page.frame.columns:
                y = col.content_top
                if page.page_index == 1 and col.side == "L":
                    y = max(y, header.rows_start_y)
                end = self.objective_end.get((page.page_index, col.side))
                if end:
                    y = max(y, end + self.spec.objective_subjective_gap_mm)
                base[(page.page_index, col.side)] = y
        return base

    def _add_block_at(self, page_index: int, side: str, q, major, minor: int,
                      y: float, column_blocks: dict[str, _ColumnBlocks]) -> SubjectiveBlockLayout:
        page = self._get_page(page_index)
        col = page.frame.column(side)
        block, _ = build_block(
            self.project, self.spec, page_index=page_index, column=col,
            question=q, number=self.number_map[q.id], y=y,
            major_index=major.major_index, major_label=major.major_label,
            minor_number=minor, section_id=f"sec-{major.kind}",
        )
        page.subjective_blocks.append(block)
        column_blocks.setdefault(col.column_id, _ColumnBlocks(page_index, col)).blocks.append(block)
        self.page_content.add(page_index)
        return block

    def _place_auto_subjective(self, flow: _Flow, subjective_majors,
                               column_blocks: dict[str, _ColumnBlocks]) -> None:
        project = self.project
        q_by_id = {q.id: q for q in project.subjective_questions}
        for major in subjective_majors:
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
                block = self._add_block_at(flow.page_index, flow.side, q, major,
                                           major.minor_numbers[q.id], flow.y, column_blocks)
                flow.y = block.rect.bottom

    def _place_manual_subjective(self, subjective_majors,
                                 column_blocks: dict[str, _ColumnBlocks],
                                 header: HeaderLayout) -> None:
        """教师手动指定页/栏时：按锚点放置；未指定锚点的题跟随上一题。"""
        project = self.project
        q_by_id = {q.id: q for q in project.subjective_questions}
        major_of = {qid: item[0] for qid, item in project.major_index_map().items()}
        minor_of = {qid: item[1] for qid, item in project.major_index_map().items()}
        base = self._manual_base_y(header)
        slot_y: dict[tuple[int, str], float] = {}
        used_headers: set[str] = set()
        last_key: tuple[int, str] | None = None
        ordered = [(n, q) for n, q in project.numbered_subjective()]
        for _number, q in ordered:
            if q.slot_page is None or q.slot_column is None:
                key = last_key or (1, "R")
            else:
                key = (max(1, int(q.slot_page)), q.slot_column)
            if last_key is not None and (key[0], key[1] == "R") < \
                    (last_key[0], last_key[1] == "R"):
                key = last_key
            major = major_of[q.id]
            minor = minor_of[q.id]
            needs_header = major.kind not in used_headers
            while True:
                page_index, side = key
                page = self._get_page(page_index)
                col = page.frame.column(side)
                y = slot_y.get(key, base.get(key, col.content_top))
                header_h = 9.0 if needs_header else 0.0
                if y + header_h + q.height_mm <= col.content_bottom + 1e-6:
                    break
                if q.height_mm + header_h > col.content_bottom - col.content_top + 1e-6:
                    self.issues.append(ValidationIssue(
                        "error", "subjective_block_too_tall",
                        f"第{major.major_label}{minor}题高度 {q.height_mm:.1f} mm，"
                        "超过整栏可用高度；请降低题高。",
                        page_index=page_index, question_id=q.id,
                    ))
                    break
                next_flow = self._advance(_Flow(page_index, side, col, y))
                key = (next_flow.page_index, next_flow.side)
            if needs_header:
                flow = _Flow(page_index, side, col, y)
                self._add_section_header(flow, Rect(col.rect.x + 2.0, round(y, 6),
                                                    round(col.rect.w - 4.0, 6), 7.0), major)
                y += 9.0
                used_headers.add(major.kind)
            block = self._add_block_at(page_index, side, q, major, minor, y, column_blocks)
            slot_y[key] = block.rect.bottom
            last_key = key
        # 手动跳到后续页时，中间没有任何内容的页面视为显式空白答题页
        for page in self.pages[1:]:
            if not page.objective_rows and not page.subjective_blocks:
                page.blank = True

    def _stretch_last_blocks(self, column_blocks: dict[str, _ColumnBlocks]) -> None:
        if not self.project.layout_options.fill_last_block:
            return
        for col_blocks in column_blocks.values():
            blocks = col_blocks.blocks
            if not blocks:
                continue
            last = blocks[-1]
            bottom = col_blocks.column.rect.bottom
            if bottom - last.rect.y > last.rect.h + 1e-6:
                new_h = bottom - last.rect.y
                last.rect = Rect(last.rect.x, last.rect.y, last.rect.w, new_h)
                last.answer_roi = Rect(last.answer_roi.x, last.answer_roi.y,
                                       last.answer_roi.w,
                                       max(4.0, new_h - self.spec.subjective_header_height_mm - 4.0))
                question = next(q for q in self.project.subjective_questions
                                if q.id == last.question_id)
                if question.has_stem_image:
                    x, y, w, h = question.stem_rect_or_default(last.rect.w, new_h)
                    last.stem_image_rect = Rect(round(last.rect.x + x, 6),
                                                round(last.rect.y + y, 6),
                                                round(w, 6), round(h, 6))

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
            # y and height are independently rounded to six decimal places.
            # Equal redistribution (e.g. thirds after a page move) can put the
            # same physical edge in adjacent quantization buckets. Reuse the
            # preceding bottom rather than creating a second anchor pair.
            is_shared = index > 0 and abs(blocks[index - 1].rect.bottom - block.rect.y) <= 2e-6
            if top is None and is_shared:
                previous = blocks[index - 1]
                top = top_by_bottom.get((previous.column_id, round(previous.rect.bottom, 6)))
            if top is None:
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
            last = index == len(blocks) - 1
            draggable_last = last and not self.project.layout_options.fill_last_block
            bottom = make(block.question_id, None, block.rect.bottom,
                          shared=False, draggable=draggable_last,
                          drag_kind="last_bottom" if draggable_last else "")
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
