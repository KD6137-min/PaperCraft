"""版面与定位协议校验器。

区分错误（禁止导出）与警告（教师确认后可导出）。检查覆盖规范第 12 节：
纸张/栏宽、区域越界、题号连续、客观题先于主观题、互相覆盖、标记白区、
ROI 与标记关系、分隔线端点、最小尺寸、奇偶页镜像、页码、ID 唯一与引用完整、
锚点计数不变量、分值、文字溢出。
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict

from app.model.question import OBJECTIVE_TYPE_NAMES, SUBJECTIVE_KIND_LABELS

from .types import LayoutResult, Marker, Rect, ValidationIssue

TOL = 1e-4
MIN_MARKER_GAP_MM = 0.3


def text_width_mm(text: str, pt: float) -> float:
    width_em = 0.0
    for ch in text:
        code = ord(ch)
        if code < 128:
            width_em += 0.55
        elif ch in "，。、；：（）《》【】！？":
            width_em += 1.0
        else:
            width_em += 1.0
    return width_em * pt * 25.4 / 72.0


def _seg_rect_distance(rect: Rect, x1: float, y1: float, x2: float, y2: float) -> float:
    """矩形到线段（水平或垂直）的最小距离；相交返回 0。"""
    if abs(y1 - y2) < TOL:  # 水平线
        dx = max(x1 - rect.right, rect.x - x2, 0.0)
        dy = max(y1 - rect.bottom, rect.y - y1, 0.0)
        if dx == 0.0 and dy == 0.0:
            return 0.0
        return math.hypot(dx, dy)
    if abs(x1 - x2) < TOL:  # 垂直线
        dx = max(x1 - rect.right, rect.x - x1, 0.0)
        dy = max(y1 - rect.bottom, rect.y - y2, 0.0)
        if dx == 0.0 and dy == 0.0:
            return 0.0
        return math.hypot(dx, dy)
    return 0.0


class _Validator:
    def __init__(self, result: LayoutResult):
        self.r = result
        self.project = result.project
        self.spec = result.project.paper_spec
        self.issues: list[ValidationIssue] = list(result.issues)
        self.marker_ids = Counter()
        self.ref_ids: list[tuple[str, str]] = []

    def add(self, severity: str, code: str, message: str,
            page_index: int | None = None, question_id: str | None = None) -> None:
        self.issues.append(ValidationIssue(severity, code, message, page_index, question_id))

    def run(self) -> None:
        if not self.r.pages:
            self.add("error", "no_pages", "布局未生成任何页面。")
        self._check_page_frames()
        self._check_numbering()
        self._check_markers()
        self._check_rects()
        self._check_student_id()
        self._check_scores()
        self._check_text()
        self._check_page_usage()
        self._check_references()
        self._check_invariants()
        self.r.issues = self.issues

    # ---------- 页面 ----------
    def _check_page_frames(self) -> None:
        spec = self.spec
        for page in self.r.pages:
            f = page.frame
            if abs(page.frame.width_mm - spec.width_mm) > TOL or \
                    abs(page.frame.height_mm - spec.height_mm) > TOL:
                self.add("error", "page_size", "页面尺寸与纸张设置不一致。", page.page_index)
            expected_x = spec.seal_width_mm if page.page_index % 2 == 1 else spec.outer_margin_mm
            if abs(f.frame_rect.x - expected_x) > TOL:
                self.add("error", "frame_mirror",
                         f"第 {page.page_index} 页页框 x={f.frame_rect.x:.2f} mm，"
                         f"应为 {expected_x:.2f} mm（奇偶页镜像）。", page.page_index)
            if abs(f.divider_x - (f.frame_rect.x + f.frame_rect.w / 2)) > TOL:
                self.add("error", "divider", "分栏线不在页框横向中点。", page.page_index)
            if not f.frame_rect.intersects(Rect(0, 0, spec.width_mm, spec.height_mm),
                                           gap=0) or f.frame_rect.x < 0 or f.frame_rect.y < 0 \
                    or f.frame_rect.right > spec.width_mm + TOL \
                    or f.frame_rect.bottom > spec.height_mm + TOL:
                self.add("error", "frame_outside", "页框超出纸张范围。", page.page_index)
            if not page.footer_text:
                self.add("error", "footer_missing", "页脚页码缺失。", page.page_index)
            elif f"第 {page.page_index} 页" not in page.footer_text:
                self.add("error", "footer_wrong", "页脚页码与实际页序不一致。", page.page_index)
            if self.r.page_count and f"共 {self.r.page_count} 页" not in page.footer_text:
                self.add("error", "footer_total", "页脚总页数与实际页数不一致。", page.page_index)
            if page.header is not None and page.page_index != 1:
                self.add("error", "header_repeat", "学号区只能出现在第 1 页。", page.page_index)
            if page.page_index == 1 and page.header is None:
                self.add("error", "header_missing", "第 1 页缺少学号/信息头部。", 1)

    # ---------- 题号顺序 ----------
    def _check_numbering(self) -> None:
        project = self.project
        numbers: list[int] = []
        reading: list[tuple[int, int, float, int]] = []
        for page in self.r.pages:
            for col in page.frame.columns:
                order = 0 if col.side == "L" else 1
                for row in page.objective_rows:
                    if row.column_id == col.column_id:
                        for q in page.objective_questions:
                            if q.question_id in row.question_ids:
                                reading.append((page.page_index, order, row.rect.y, q.number))
                for block in page.subjective_blocks:
                    if block.column_id == col.column_id:
                        reading.append((page.page_index, order, block.rect.y, block.number))
                if page.header and col.side == "L":
                    pass
        for page in self.r.pages:
            for q in page.objective_questions:
                numbers.append(q.number)
            for b in page.subjective_blocks:
                numbers.append(b.number)
        if numbers:
            expected = list(range(1, len(numbers) + 1))
            if sorted(numbers) != expected:
                self.add("error", "numbering_gap",
                         f"题号必须从 1 连续编号；实际得到 {sorted(numbers)[:5]}…（共 {len(numbers)} 题）。")
            ordered = [n for *_rest, n in sorted(reading, key=lambda t: (t[0], t[1], t[2], t[3]))]
            if ordered != sorted(ordered):
                self.add("error", "numbering_order",
                         "阅读顺序中的题号不递增，可能存在题目跨栏顺序错误。")
        objective_max = max((q.number for p in self.r.pages for q in p.objective_questions), default=0)
        for page in self.r.pages:
            for b in page.subjective_blocks:
                if b.number <= objective_max:
                    self.add("error", "objective_after_subjective",
                             f"第 {b.number} 题是主观题，但出现在客观题之前。",
                             page.page_index, b.question_id)
        if len(set(numbers)) != len(numbers):
            self.add("error", "duplicate_number", "题号存在重复。")

    # ---------- 标记 ----------
    def _check_markers(self) -> None:
        spec = self.spec
        all_markers: list[Marker] = []
        for page in self.r.pages:
            markers = page.markers
            all_markers.extend(markers)
            for m in markers:
                self.marker_ids[m.id] += 1
                if not m.rect.is_valid():
                    self.add("error", "marker_invalid", f"标记 {m.id} 尺寸无效。", page.page_index)
                if m.rect.x < -TOL or m.rect.y < -TOL or m.rect.right > spec.width_mm + TOL \
                        or m.rect.bottom > spec.height_mm + TOL:
                    self.add("error", "marker_outside",
                             f"标记 {m.id} 超出纸张范围。", page.page_index)
                if m.page_index != page.page_index:
                    self.add("error", "marker_page", f"标记 {m.id} 的页索引不一致。", page.page_index)
                if m.role == "page_corner":
                    if abs(m.rect.w - spec.corner_marker_size_mm) > TOL or \
                            abs(m.rect.h - spec.corner_marker_size_mm) > TOL:
                        self.add("error", "marker_size", f"页角标记 {m.id} 尺寸应为 5×5 mm。", page.page_index)
                elif m.role == "page_direction":
                    if abs(m.rect.w - spec.direction_marker_w_mm) > TOL or \
                            abs(m.rect.h - spec.direction_marker_h_mm) > TOL:
                        self.add("error", "marker_size", f"方向标记 {m.id} 尺寸错误。", page.page_index)
                # 标记与页框/分栏线净距
                f = page.frame.frame_rect
                for (x1, y1, x2, y2), label in (
                    ((f.x, f.y, f.right, f.y), "页框上边"),
                    ((f.x, f.bottom, f.right, f.bottom), "页框下边"),
                    ((f.x, f.y, f.x, f.bottom), "页框左边"),
                    ((f.right, f.y, f.right, f.bottom), "页框右边"),
                    ((page.frame.divider_x, f.y, page.frame.divider_x, f.bottom), "分栏线"),
                ):
                    d = _seg_rect_distance(m.rect, x1, y1, x2, y2)
                    if d < MIN_MARKER_GAP_MM - TOL:
                        self.add("error", "marker_touches_line",
                                 f"标记 {m.id} 与{label}净距 {d:.2f} mm < {MIN_MARKER_GAP_MM} mm。",
                                 page.page_index)
                if m.role == "student_id_corner_anchor" and \
                        (abs(m.rect.w - spec.student_corner_marker_w_mm) > TOL or
                         abs(m.rect.h - spec.student_corner_marker_h_mm) > TOL):
                    self.add("error", "marker_size", f"学号角标 {m.id} 尺寸错误。", page.page_index)
                if m.role == "student_id_row_anchor" and \
                        (abs(m.rect.w - spec.student_row_marker_w_mm) > TOL or
                         abs(m.rect.h - spec.student_row_marker_h_mm) > TOL):
                    self.add("error", "marker_size", f"学号行标 {m.id} 尺寸错误。", page.page_index)
                if m.role == "subjective_boundary_anchor" and \
                        (abs(m.rect.w - spec.subjective_boundary_marker_w_mm) > TOL or
                         abs(m.rect.h - spec.subjective_boundary_marker_h_mm) > TOL):
                    self.add("error", "marker_size", f"主观题分隔线黑块 {m.id} 尺寸错误。", page.page_index)
            # 同页标记互不接触
            for i in range(len(markers)):
                for j in range(i + 1, len(markers)):
                    a, b = markers[i], markers[j]
                    gap = _rect_gap(a.rect, b.rect)
                    if gap < MIN_MARKER_GAP_MM - TOL:
                        self.add("error", "marker_collision",
                                 f"标记 {a.id} 与 {b.id} 净距 {gap:.2f} mm 过小。", page.page_index)

        for mid, count in self.marker_ids.items():
            if count > 1:
                self.add("error", "duplicate_marker_id", f"标记 ID {mid} 重复 {count} 次。")

        # 客观题逐题锚点不变量
        total_q = 0
        for page in self.r.pages:
            for q in page.objective_questions:
                total_q += 1
                ids = q.marker_ids
                if len(ids) != 2:
                    self.add("error", "q_anchor_count",
                             f"第 {q.number} 题应有 2 个逐题锚点，实际 {len(ids)}。",
                             page.page_index, q.question_id)
                    continue
                found = [page.marker(mid) for mid in ids if any(m.id == mid for m in page.markers)]
                if len(found) != 2:
                    self.add("error", "q_anchor_missing",
                             f"第 {q.number} 题的逐题锚点引用无法解析。", page.page_index, q.question_id)
                    continue
                sides = {m.side for m in found}
                if sides != {"left", "right"}:
                    self.add("error", "q_anchor_sides",
                             f"第 {q.number} 题锚点必须一左一右。", page.page_index, q.question_id)
                if any(m.owner_id != q.question_id for m in found):
                    self.add("error", "q_anchor_owner",
                             f"第 {q.number} 题锚点 owner 不一致。", page.page_index, q.question_id)
                left = next((m for m in found if m.side == "left"), None)
                right = next((m for m in found if m.side == "right"), None)
                if left and right:
                    gap = right.rect.x - left.rect.right
                    if gap < 1.0 - TOL:
                        self.add("error", "q_anchor_gap",
                                 f"第 {q.number} 题左右锚点水平净距仅 {gap:.2f} mm。",
                                 page.page_index, q.question_id)
                for m in found:
                    if m.rect.y < q.question_rect.y - TOL or m.rect.bottom > q.question_rect.bottom + TOL:
                        self.add("error", "q_anchor_outside",
                                 f"第 {q.number} 题锚点超出题目列范围。", page.page_index, q.question_id)
                # 题号文字带与锚点
                number_w = text_width_mm(str(q.number), 7.0)
                num_rect = Rect.around(q.number_center[0], q.number_center[1], number_w, 2.6)
                for m in found:
                    if m.rect.intersects(num_rect):
                        self.add("error", "anchor_touches_number",
                                 f"第 {q.number} 题锚点压到题号文字。", page.page_index, q.question_id)

        # 大题号/小题号与项目一致
        major_map = self.project.major_index_map()
        for page in self.r.pages:
            for q in page.objective_questions:
                item = major_map.get(q.question_id)
                if item is None:
                    self.add("error", "major_missing",
                             f"第 {q.number} 题未归入任何大题。", page.page_index, q.question_id)
                else:
                    section, minor = item
                    if q.minor_number != minor or q.major_label != section.major_label:
                        self.add("error", "minor_number",
                                 f"第 {q.number} 题小题号与大题分组不一致。",
                                 page.page_index, q.question_id)
            for b in page.subjective_blocks:
                item = major_map.get(b.question_id)
                if item is None:
                    self.add("error", "major_missing",
                             f"第 {b.number} 题未归入任何大题。", page.page_index, b.question_id)
                    continue
                section, minor = item
                if b.minor_number != minor or b.major_label != section.major_label:
                    self.add("error", "minor_number",
                             f"第 {b.number} 题小题号与大题分组不一致。",
                             page.page_index, b.question_id)

        # 横排侧标不变量
        for page in self.r.pages:
            for row in page.objective_rows:
                k = len(row.option_labels)
                expected = 2 * (k + 2)
                if len(row.marker_ids) != expected:
                    self.add("error", "row_anchor_count",
                             f"横排 {row.id} 应有 {expected} 个侧标，实际 {len(row.marker_ids)}。",
                             page.page_index)
                for mid in row.marker_ids:
                    matches = [m for m in page.markers if m.id == mid]
                    if not matches:
                        self.add("error", "row_anchor_missing",
                                 f"横排 {row.id} 的侧标 {mid} 不存在。", page.page_index)
                        continue
                    m = matches[0]
                    if m.owner_type != "objective_row" or m.owner_id != row.id:
                        self.add("error", "row_anchor_owner",
                                 f"横排侧标 {mid} owner 错误。", page.page_index)
                    if m.side not in {"left", "right"}:
                        self.add("error", "row_anchor_side", f"横排侧标 {mid} 缺少左右侧别。", page.page_index)
                # 选项行中心 y 与侧标 y 对应
                for j, cy in enumerate(row.option_center_y):
                    for mid in row.option_marker_ids[j]:
                        m = next((x for x in page.markers if x.id == mid), None)
                        if m and abs(m.rect.cy - cy) > TOL:
                            self.add("error", "row_option_marker_y",
                                     f"横排 {row.id} 选项 {j} 侧标 y 与选项中心不对齐。", page.page_index)
                for mid, y in ((row.top_marker_ids[0], row.rect.y + 1.5),
                               (row.bottom_marker_ids[0], row.rect.bottom - 1.0)):
                    m = next((x for x in page.markers if x.id == mid), None)
                    if m and abs(m.rect.cy - y) > TOL:
                        self.add("error", "row_boundary_marker_y",
                                 f"横排 {row.id} 上/下界侧标 y 不正确。", page.page_index)

        # 边界标记
        for page in self.r.pages:
            for b in page.boundaries:
                for mid in b.marker_ids:
                    m = next((x for x in page.markers if x.id == mid), None)
                    if m is None:
                        self.add("error", "boundary_marker_missing",
                                 f"边界 {b.id} 的标记 {mid} 不存在。", page.page_index)
                        continue
                    if abs(m.rect.cy - b.y) > TOL:
                        self.add("error", "boundary_marker_y",
                                 f"边界 {b.id} 的标记 {mid} 与分隔线 y 不一致。", page.page_index)
                    if m.owner_type != "boundary" or m.owner_id != b.id:
                        self.add("error", "boundary_marker_owner",
                                 f"边界 {b.id} 的标记 {mid} owner 错误。", page.page_index)

    # ---------- 区域 ----------
    def _check_rects(self) -> None:
        spec = self.spec
        for page in self.r.pages:
            frame = page.frame.frame_rect
            page_rect = Rect(0, 0, spec.width_mm, spec.height_mm)
            # 客观题只允许首页左栏
            for row in page.objective_rows:
                if not (page.page_index == 1 and row.column_id == "p1-L"):
                    self.add("error", "objective_location",
                             "客观题只允许出现在首页左半栏。", page.page_index)
            # 客观题
            row_rects: list[Rect] = []
            for row in page.objective_rows:
                col = page.frame.column("R" if row.column_id.endswith("-R") else "L")
                if not row.rect.is_valid():
                    self.add("error", "row_invalid", f"横排 {row.id} 矩形无效。", page.page_index)
                if not _contains(col.inner_rect, row.rect, tol=TOL):
                    self.add("error", "row_outside",
                             f"横排 {row.id} 超出栏内有效区域。", page.page_index)
                if not _contains(page_rect, row.rect, tol=TOL):
                    self.add("error", "row_outside_page", f"横排 {row.id} 超出纸张。", page.page_index)
                for other in row_rects:
                    if row.rect.intersection_area(other) > TOL:
                        self.add("error", "row_overlap", f"横排 {row.id} 与其它横排重叠。", page.page_index)
                row_rects.append(row.rect)
                for q in page.objective_questions:
                    if q.row_id != row.id:
                        continue
                    if not q.question_rect.is_valid():
                        self.add("error", "question_rect_invalid",
                                 f"第 {q.number} 题矩形无效。", page.page_index, q.question_id)
                    if not _contains(row.rect, q.question_rect, tol=TOL):
                        self.add("error", "q_outside_row",
                                 f"第 {q.number} 题列超出横排范围。", page.page_index, q.question_id)
                    if len(q.bubbles) != len(row.option_labels):
                        self.add("error", "bubble_count",
                                 f"第 {q.number} 题填涂格数量 {len(q.bubbles)} 与选项数 "
                                 f"{len(row.option_labels)} 不一致。", page.page_index, q.question_id)
                    if len({b.value for b in q.bubbles}) != len(q.bubbles):
                        self.add("error", "bubble_values",
                                 f"第 {q.number} 题选项值重复。", page.page_index, q.question_id)
                    for bubble in q.bubbles:
                        if not bubble.rect.is_valid():
                            self.add("error", "bubble_invalid",
                                     f"第 {q.number} 题填涂格矩形无效。", page.page_index, q.question_id)
                        if abs(bubble.rect.w - spec.objective_bubble_w_mm) > TOL or \
                                abs(bubble.rect.h - spec.objective_bubble_h_mm) > TOL:
                            self.add("error", "bubble_size",
                                     f"第 {q.number} 题填涂格尺寸错误。", page.page_index, q.question_id)
                        if not _contains(q.question_rect, bubble.rect, tol=TOL):
                            self.add("error", "bubble_outside",
                                     f"第 {q.number} 题填涂格超出题目列。", page.page_index, q.question_id)
                        for m in page.markers:
                            if bubble.rect.intersects(m.rect):
                                self.add("error", "bubble_hits_marker",
                                         f"第 {q.number} 题填涂 ROI 与标记 {m.id} 重叠。",
                                         page.page_index, q.question_id)
            # 横排之间是否重叠（跨题型段）
            if len(row_rects) != len(page.objective_rows):
                pass
            # 主观题
            blocks = page.subjective_blocks
            for b in blocks:
                col = page.frame.column("R" if b.column_id.endswith("-R") else "L")
                if not b.rect.is_valid():
                    self.add("error", "block_invalid",
                             f"第 {b.number} 题题框矩形无效。", page.page_index, b.question_id)
                if not _contains(col.rect, b.rect, tol=TOL):
                    self.add("error", "block_outside",
                             f"第 {b.number} 题题框超出栏范围。", page.page_index, b.question_id)
                if not _contains(b.rect, b.answer_roi, tol=TOL):
                    self.add("error", "roi_outside",
                             f"第 {b.number} 题作答 ROI 超出题框。", page.page_index, b.question_id)
                if b.answer_roi.w <= 0 or b.answer_roi.h <= 0:
                    self.add("error", "roi_invalid",
                             f"第 {b.number} 题作答 ROI 尺寸无效。", page.page_index, b.question_id)
                q_def = next((q for q in self.project.subjective_questions
                              if q.id == b.question_id), None)
                if q_def is not None:
                    from app.model.question import MIN_SUBJECTIVE_ANSWER
                    min_ans = MIN_SUBJECTIVE_ANSWER.get(q_def.kind, 25.0)
                    if b.rect.h < q_def.min_height_mm - TOL:
                        self.add("error", "subjective_min_height",
                                 f"第 {b.number} 题整块高度 {b.rect.h:.1f} mm 小于最小 "
                                 f"{q_def.min_height_mm:.1f} mm。", page.page_index, b.question_id)
                    if b.answer_roi.h < min_ans - TOL:
                        self.add("error", "answer_min_height",
                                 f"第 {b.number} 题净作答高度 {b.answer_roi.h:.1f} mm 小于最小 "
                                 f"{min_ans:g} mm。", page.page_index, b.question_id)
                for m in page.markers:
                    if b.answer_roi.intersects(m.rect):
                        self.add("error", "roi_hits_marker",
                                 f"第 {b.number} 题作答 ROI 与标记 {m.id} 重叠。",
                                 page.page_index, b.question_id)
                for boundary_id in (b.top_boundary_id, b.bottom_boundary_id):
                    if not any(boundary_id == x.id for x in page.boundaries):
                        self.add("error", "boundary_ref",
                                 f"第 {b.number} 题引用的边界 {boundary_id} 不存在。",
                                 page.page_index, b.question_id)
            for i in range(len(blocks)):
                for j in range(i + 1, len(blocks)):
                    a, c = blocks[i], blocks[j]
                    if a.rect.intersection_area(c.rect) > TOL:
                        self.add("error", "block_overlap",
                                 f"第 {a.number} 题与第 {c.number} 题题框重叠。", page.page_index)
            for b in blocks:
                for row in page.objective_rows:
                    if b.rect.intersection_area(row.rect) > TOL:
                        self.add("error", "block_row_overlap",
                                 f"第 {b.number} 题题框与客观题横排重叠。", page.page_index, b.question_id)
            # 大题题头：在栏内、不与题目/横排重叠、文字可容纳
            for header in page.section_headers:
                col = page.frame.column("R" if header.column_id.endswith("-R") else "L")
                if not header.rect.is_valid() or not _contains(col.rect, header.rect, tol=TOL):
                    self.add("error", "section_header_outside",
                             f"大题题头 {header.id} 超出栏范围。", page.page_index)
                for row in page.objective_rows:
                    if header.rect.intersects(row.rect):
                        self.add("error", "section_header_overlap",
                                 f"大题题头 {header.id} 与横排重叠。", page.page_index)
                for blk in page.subjective_blocks:
                    if header.rect.intersects(blk.rect):
                        self.add("error", "section_header_overlap",
                                 f"大题题头 {header.id} 与题目框重叠。", page.page_index,
                                 blk.question_id)
                if text_width_mm(header.text, 8.2) > header.rect.w - 2:
                    self.add("warning", "text_overflow",
                             f"大题题头“{header.text[:12]}…”过长，将被省略。", page.page_index)
            # 边界
            for bound in page.boundaries:
                col = page.frame.column("R" if bound.column_id.endswith("-R") else "L")
                if not (col.rect.y - TOL <= bound.y <= col.rect.bottom + TOL):
                    self.add("error", "boundary_outside",
                             f"分隔线 {bound.id} 超出栏范围。", page.page_index)
                if bound.x1 < col.rect.x - TOL or bound.x2 > col.rect.right + TOL:
                    self.add("error", "boundary_x",
                             f"分隔线 {bound.id} 横向超出栏。", page.page_index)
                for mid in bound.marker_ids:
                    m = next((x for x in page.markers if x.id == mid), None)
                    if m and m.rect.intersects(Rect(bound.x1, bound.y, bound.x2 - bound.x1, 0.01)):
                        self.add("error", "boundary_marker_touches_line",
                                 f"分隔线 {bound.id} 的端点与黑块接触。", page.page_index)
            # 头部与客观题不重叠
            if page.header:
                h = page.header
                if page.objective_rows and page.objective_rows[0].rect.y < h.rows_start_y - TOL:
                    self.add("error", "header_overlap",
                             "客观题横排侵入首页头部区域。", page.page_index)
                for r, name in ((h.title_rect, "课程标题"), (h.objective_header_rect, "客观题标题")):
                    if h.score_table_rect and r.intersects(h.score_table_rect):
                        self.add("error", "header_overlap", f"{name}与评分表重叠。", page.page_index)
                    if r.intersects(h.rect):
                        self.add("error", "header_overlap", f"{name}与信息区重叠。", page.page_index)
                if h.score_table_rect and h.score_table_rect.intersects(h.rect):
                    self.add("error", "header_overlap", "评分表覆盖学号/信息区。", page.page_index)
                # 标题/评分表在栏内
                for r in [x for x in (h.score_table_rect, h.title_rect, h.objective_header_rect) if x]:
                    if r.right > h.rect.right + TOL or r.x < h.rect.x - TOL:
                        self.add("error", "header_width", "首页头部元素超出栏宽。", page.page_index)
                frame = page.frame.frame_rect
                for name, r in (("信息区", h.info_rect), ("学号区", h.student.rect),
                                ("评分表", h.score_table_rect), ("答题提示", h.note_rect),
                                ("课程标题", h.title_rect),
                                ("客观题题头", h.objective_header_rect)):
                    if r is None:
                        continue
                    if r.y < frame.y - TOL or r.bottom > frame.bottom + TOL:
                        self.add("error", "header_vertical",
                                 f"首页{name}超出页框上下边界（纸张高度过小）。", page.page_index)
                if h.rows_start_y > page.frame.column("L").content_bottom + TOL:
                    self.add("error", "header_budget",
                             "纸张高度不足以容纳首页头部与客观题区域。", page.page_index)

    # ---------- 学号 ----------
    def _check_student_id(self) -> None:
        spec = self.spec
        pages = [p for p in self.r.pages if p.header]
        if not pages:
            return
        page = pages[0]
        s = page.header.student
        if s.digits != self.project.student_digits:
            self.add("error", "student_digits", "学号位数与项目设置不一致。", 1)
        expected = s.digits * 10
        if len(s.bubbles) != expected:
            self.add("error", "student_roi_count",
                     f"学号区应有 {s.digits}×10 = {expected} 个填涂 ROI，实际 {len(s.bubbles)}。", 1)
        seen = {(b.digit_index, b.value) for b in s.bubbles}
        if len(seen) != expected:
            self.add("error", "student_roi_duplicate", "学号区 ROI 的位次/数字组合重复。", 1)
        for b in s.bubbles:
            if abs(b.rect.w - spec.student_bubble_w_mm) > TOL or \
                    abs(b.rect.h - spec.student_bubble_h_mm) > TOL:
                self.add("error", "student_roi_size", "学号填涂 ROI 尺寸错误。", 1)
            if not _contains(s.rect, b.rect, tol=TOL):
                self.add("error", "student_roi_outside", "学号填涂 ROI 超出学号区。", 1)
            for m in page.markers:
                if m.role.startswith("student_id") and b.rect.intersects(m.rect):
                    self.add("error", "student_roi_hits_marker",
                             f"学号 ROI 与标记 {m.id} 重叠。", 1)
        row_left = [m for m in page.markers if m.role == "student_id_row_anchor" and m.side == "left"]
        row_right = [m for m in page.markers if m.role == "student_id_row_anchor" and m.side == "right"]
        if len(row_left) != 10 or len(row_right) != 10:
            self.add("error", "student_row_markers",
                     f"学号区每侧应有 10 个行标记，实际左 {len(row_left)}、右 {len(row_right)}。", 1)
        corners = [m for m in page.markers if m.role == "student_id_corner_anchor"]
        if len(corners) != 4:
            self.add("error", "student_corner_markers",
                     f"学号区应有 4 个局部角标，实际 {len(corners)}。", 1)
        if not _contains(page.header.rect, s.rect, tol=TOL):
            self.add("error", "student_region_outside", "学号区超出首页头部带。", 1)
        if page.header.info_rect.w < spec.student_min_info_width_mm - TOL:
            self.add("error", "student_info_width", "考试信息区宽度不足。", 1)
        if s.rect.intersects(page.header.info_rect):
            self.add("error", "student_info_overlap", "学号区与考试信息区重叠。", 1)

    # ---------- 分值/文字 ----------
    def _check_scores(self) -> None:
        project = self.project
        computed = project.total_score
        if abs(computed - project.target_total_score) > 1e-6:
            self.add("warning", "score_mismatch",
                     f"当前总分 {computed:g} 分，与目标总分 {project.target_total_score:g} 分不一致；"
                     "请调整分值或显式确认后导出。")
        for page in self.r.pages:
            for q in page.objective_questions:
                if q.score < 0:
                    self.add("error", "negative_score", f"第 {q.number} 题分值无效。", page.page_index)
            for b in page.subjective_blocks:
                if b.score < 0:
                    self.add("error", "negative_score", f"第 {b.number} 题分值无效。", page.page_index)

    def _check_text(self) -> None:
        project = self.project
        spec = self.spec
        pages = [p for p in self.r.pages if p.header]
        if not pages:
            return
        h = pages[0].header
        title_text = project.school_name
        if text_width_mm(title_text, 10.5) > spec.width_mm - 40:
            self.add("warning", "text_overflow", "页首学校名称过长，可能无法完整显示。", 1)
        info_lines = [
            f"考试时间：{project.exam_duration_min} 分钟",
            f"课程名称：{project.course_name}",
            f"适用班级：{project.class_names}",
        ]
        for line in info_lines:
            if text_width_mm(line, 8.5) > h.info_rect.w - 2:
                self.add("warning", "text_overflow",
                         f"考试信息“{line[:12]}…”超过信息区宽度，将被省略显示。", 1)
        course_title = f"{project.course_name}（{project.variant} 卷）"
        if text_width_mm(course_title, 12.0) > h.title_rect.w - 4:
            self.add("warning", "text_overflow", "课程标题过长，将被缩小显示。", 1)
        summary = self._objective_header_text()
        if text_width_mm(summary, 8.5) > h.objective_header_rect.w - 2:
            self.add("warning", "text_overflow", "客观题标题/填涂说明过长，可能被省略。", 1)

    def _objective_header_text(self) -> str:
        project = self.project
        parts = []
        n = 1
        for s in project.objective_sections:
            if s.count:
                end = n + s.count - 1
                parts.append(f"{s.label} {n}–{end}（每题{s.score_per_question:g}分）")
                n = end + 1
        return "；".join(parts) + "　请用2B铅笔填涂"

    # ---------- 页使用 ----------
    def _check_page_usage(self) -> None:
        for page in self.r.pages:
            has_content = bool(page.objective_rows or page.subjective_blocks or page.header)
            if page.blank:
                if page.page_index == 1:
                    self.add("error", "blank_first_page", "第 1 页不能是空白答题页。", 1)
                if has_content:
                    self.add("error", "blank_not_empty",
                             "标记为空白答题页的页面仍包含题目内容。", page.page_index)
                continue
            if not has_content:
                self.add("error", "empty_page", "存在无用途的空白页。", page.page_index)
            if page.page_index > 1 and not (page.objective_rows or page.subjective_blocks):
                self.add("error", "unused_page", "末尾存在无用途的空白页。", page.page_index)

    # ---------- 引用 ----------
    def _check_references(self) -> None:
        by_id = defaultdict(list)
        for page in self.r.pages:
            for m in page.markers:
                by_id[m.id].append(m)
        referenced: set[str] = set()
        for page in self.r.pages:
            for row in page.objective_rows:
                referenced.update(row.marker_ids)
            for q in page.objective_questions:
                referenced.update(q.marker_ids)
            for b in page.subjective_blocks:
                referenced.update(b.marker_ids)
            for bound in page.boundaries:
                referenced.update(bound.marker_ids)
            if page.header:
                referenced.update(page.header.student.marker_ids)
        local_roles = {"objective_question_anchor", "objective_row_anchor",
                       "student_id_corner_anchor", "student_id_row_anchor",
                       "subjective_boundary_anchor"}
        for page in self.r.pages:
            for m in page.markers:
                if m.role in local_roles and m.id not in referenced:
                    self.add("error", "orphan_marker",
                             f"局部标记 {m.id} 未被任何题目、横排、边界或学号区引用。",
                             page.page_index)
        for page in self.r.pages:
            for row in page.objective_rows:
                for mid in row.marker_ids:
                    if mid not in by_id:
                        self.add("error", "unresolved_ref", f"横排 {row.id} 引用未定义标记 {mid}。",
                                 page.page_index)
                for qid in row.question_ids:
                    if not any(q.question_id == qid and q.page_index == page.page_index
                               for q in page.objective_questions):
                        self.add("error", "unresolved_ref",
                                 f"横排 {row.id} 引用未放置的题目 {qid}。", page.page_index)
            for q in page.objective_questions:
                for mid in q.marker_ids:
                    if mid not in by_id:
                        self.add("error", "unresolved_ref",
                                 f"第 {q.number} 题引用未定义标记 {mid}。", page.page_index, q.question_id)
            for b in page.subjective_blocks:
                for mid in b.marker_ids:
                    if mid not in by_id:
                        self.add("error", "unresolved_ref",
                                 f"第 {b.number} 题引用未定义标记 {mid}。", page.page_index, b.question_id)
            for bound in page.boundaries:
                for mid in bound.marker_ids:
                    if mid not in by_id:
                        self.add("error", "unresolved_ref",
                                 f"边界 {bound.id} 引用未定义标记 {mid}。", page.page_index)
        if self.r.layout_hash and len(self.r.layout_hash) != 64:
            self.add("error", "layout_hash", "layout_hash 不是 SHA-256 十六进制字符串。")

    # ---------- 不变量 ----------
    def _check_invariants(self) -> None:
        n_obj = self.r.counts.get("objective_questions", 0)
        anchors = self.r.counts.get("objective_question_anchors", 0)
        if anchors != 2 * n_obj:
            self.add("error", "anchor_invariant",
                     f"客观题逐题锚点应为 2N={2 * n_obj}，实际 {anchors}。")
        expected_row = sum(2 * (len(r.option_labels) + 2)
                           for p in self.r.pages for r in p.objective_rows)
        actual_row = self.r.counts.get("objective_row_anchors", 0)
        if actual_row != expected_row:
            self.add("error", "row_anchor_invariant",
                     f"横排侧标总数应为 {expected_row}，实际 {actual_row}。")
        expected_bubbles = sum(sum(1 for _ in q.bubbles)
                               for p in self.r.pages for q in p.objective_questions)
        if expected_bubbles != self.r.counts.get("objective_bubbles", 0):
            self.add("error", "bubble_invariant", "客观题填涂 ROI 计数不一致。")
        # 100 题容量验收（仅默认纸型和 20 题/排）
        if (n_obj == 100 and self.project.layout_options.rows_per_line == 20
                and abs(self.project.paper_spec.width_mm - 364.0) < TOL
                and abs(self.project.paper_spec.seal_width_mm - 36.0) < TOL
                and self.project.show_score_table):
            p1 = self.r.pages[0]
            left = p1.frame.column("L")
            on_left = [q for q in p1.objective_questions if q.column_id == left.column_id]
            if len(on_left) != 100:
                self.add("error", "capacity_100",
                         f"100 道四选项题必须全部位于首页左栏，实际仅 {len(on_left)} 题。", 1)
            else:
                rows = [r for r in p1.objective_rows if r.column_id == left.column_id]
                if len(rows) != 5 or any(abs(r.rect.w - 153.4) > 0.05 for r in rows):
                    self.add("error", "capacity_100_layout",
                             "100 题首页左栏必须为 5 横排、每排 153.4 mm 宽。", 1)
        if self.r.page_count != len(self.r.pages):
            self.add("error", "page_count", "页数与页面列表不一致。")


def _contains(outer: Rect, inner: Rect, tol: float = TOL) -> bool:
    return (inner.x >= outer.x - tol and inner.y >= outer.y - tol
            and inner.right <= outer.right + tol and inner.bottom <= outer.bottom + tol)


def _rect_gap(a: Rect, b: Rect) -> float:
    dx = max(a.x - b.right, b.x - a.right, 0.0)
    dy = max(a.y - b.bottom, b.y - a.bottom, 0.0)
    if a.intersects(b):
        return 0.0
    return math.hypot(dx, dy)


def validate_layout(result: LayoutResult) -> LayoutResult:
    _Validator(result).run()
    return result
