"""纸张、页框、栏和定位标记的几何常量。

所有尺寸单位为毫米；页面采用左上角原点、X 向右、Y 向下的坐标系。
默认值取自《MVP 实施规范 v2.0》第 5—8 节，可在高级设置中调整纸型与密封区宽度；
其余标记协议参数属于模板常量，教师不可逐项删除或移动。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from typing import Any

from .units import Rect


@dataclass
class PaperSpec:
    # 纸张
    width_mm: float = 364.0
    height_mm: float = 257.0
    # 页边距：奇数列密封区在左、偶数页在右，对侧为普通外边距
    seal_width_mm: float = 36.0
    outer_margin_mm: float = 12.0
    top_margin_mm: float = 14.0
    bottom_margin_mm: float = 11.0
    # 线宽
    frame_line_width_mm: float = 0.55
    divider_line_width_mm: float = 0.45
    table_line_width_mm: float = 0.3
    subjective_line_width_mm: float = 0.35
    # 全局定位
    corner_marker_size_mm: float = 5.0
    corner_marker_inset_mm: float = 8.0
    direction_marker_w_mm: float = 2.5
    direction_marker_h_mm: float = 5.0
    direction_marker_x_mm: float = 13.0
    direction_marker_y_mm: float = 5.5
    # 栏内安全距离
    column_padding_mm: float = 2.0
    # 首页左栏纵向预算（规范 7.1.3）
    header_top_mm: float = 17.0
    header_band_height_mm: float = 58.0
    score_table_height_mm: float = 19.0
    title_height_mm: float = 7.0
    objective_header_height_mm: float = 7.0
    block_gap_mm: float = 2.0
    # 客观题紧凑排版（规范 7.1.1 / 7.1.2）
    objective_rows_per_line: int = 20
    objective_slot_width_mm: float = 6.8
    objective_group_size: int = 5
    objective_group_gap_mm: float = 1.8
    objective_side_band_mm: float = 6.0
    objective_bubble_w_mm: float = 4.2
    objective_bubble_h_mm: float = 2.5
    objective_option_pitch_mm: float = 4.0
    objective_row_height_4opt_mm: float = 23.0
    objective_number_center_y_mm: float = 4.6
    objective_q_anchor_y_mm: float = 1.8
    objective_q_anchor_w_mm: float = 1.2
    objective_q_anchor_h_mm: float = 1.6
    objective_q_anchor_dx_mm: float = 2.15
    objective_row_anchor_w_mm: float = 3.0
    objective_row_anchor_h_mm: float = 1.5
    objective_row_top_boundary_y_mm: float = 1.5
    objective_bottom_clearance_mm: float = 1.0
    objective_side_band_center_offset_mm: float = 3.0
    # 客观题与主观题同栏时的净空
    objective_subjective_gap_mm: float = 4.0
    # 主观题
    subjective_side_band_mm: float = 7.0
    subjective_boundary_marker_w_mm: float = 4.0
    subjective_boundary_marker_h_mm: float = 2.5
    subjective_header_height_mm: float = 8.0
    subjective_answer_inset_mm: float = 8.0
    subjective_min_answer_mm: float = 12.0
    # 学号填涂矩阵（规范第 6 节）
    student_region_band_mm: float = 5.0
    student_column_pitch_mm: float = 5.5
    student_row_pitch_mm: float = 4.0
    student_bubble_w_mm: float = 4.0
    student_bubble_h_mm: float = 2.5
    student_handwrite_h_mm: float = 5.0
    student_title_h_mm: float = 5.5
    student_column_index_h_mm: float = 2.0
    student_corner_marker_w_mm: float = 4.0
    student_corner_marker_h_mm: float = 2.5
    student_row_marker_w_mm: float = 3.0
    student_row_marker_h_mm: float = 1.5
    student_min_info_width_mm: float = 48.0
    student_info_gap_mm: float = 6.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict[str, Any] | None) -> "PaperSpec":
        spec = PaperSpec()
        if not d:
            return spec
        valid = {f.name for f in fields(PaperSpec)}
        for k, v in d.items():
            if k in valid:
                setattr(spec, k, type(getattr(spec, k))(v))
        spec.sanitize()
        return spec

    def sanitize(self) -> None:
        self.width_mm = max(120.0, min(1200.0, self.width_mm))
        self.height_mm = max(100.0, min(1200.0, self.height_mm))
        self.seal_width_mm = max(0.0, min(self.width_mm / 2 - 10, self.seal_width_mm))
        self.outer_margin_mm = max(4.0, min(self.width_mm / 3, self.outer_margin_mm))
        self.top_margin_mm = max(4.0, min(self.height_mm / 3, self.top_margin_mm))
        self.bottom_margin_mm = max(4.0, min(self.height_mm / 3, self.bottom_margin_mm))
        self.objective_rows_per_line = max(5, min(20, int(self.objective_rows_per_line)))
        if self.objective_rows_per_line % self.objective_group_size:
            self.objective_rows_per_line -= self.objective_rows_per_line % self.objective_group_size
            self.objective_rows_per_line = max(5, self.objective_rows_per_line)


@dataclass(frozen=True)
class ColumnGeom:
    column_id: str
    page_index: int
    side: str  # "L" / "R"
    rect: Rect

    @property
    def inner_rect(self) -> Rect:
        return Rect(self.rect.x + 2.0, self.rect.y + 2.0, self.rect.w - 4.0, self.rect.h - 4.0)

    @property
    def content_top(self) -> float:
        return self.rect.y + 2.0

    @property
    def content_bottom(self) -> float:
        return self.rect.bottom - 2.0


@dataclass(frozen=True)
class PageFrame:
    page_index: int
    width_mm: float
    height_mm: float
    frame_rect: Rect
    divider_x: float
    seal_side: str  # "left" / "right"
    seal_line_x: float
    columns: tuple[ColumnGeom, ...]

    @property
    def is_odd(self) -> bool:
        return self.page_index % 2 == 1

    def column(self, side: str) -> ColumnGeom:
        for c in self.columns:
            if c.side == side:
                return c
        raise KeyError(side)


def page_frame(spec: PaperSpec, page_index: int, extra_height_mm: float = 0.0) -> PageFrame:
    """构造第 page_index（从 1 开始）页的页框与双栏几何。"""
    odd = page_index % 2 == 1
    frame_x = spec.seal_width_mm if odd else spec.outer_margin_mm
    frame_w = spec.width_mm - spec.seal_width_mm - spec.outer_margin_mm
    frame_y = spec.top_margin_mm
    frame_h = spec.height_mm - spec.top_margin_mm - spec.bottom_margin_mm + extra_height_mm
    frame = Rect(round(frame_x, 6), round(frame_y, 6), round(frame_w, 6), round(frame_h, 6))
    divider_x = frame.x + frame.w / 2.0
    left = Rect(frame.x, frame.y, frame.w / 2.0, frame.h)
    right = Rect(divider_x, frame.y, frame.w / 2.0, frame.h)
    cols = (
        ColumnGeom(f"p{page_index}-L", page_index, "L", left),
        ColumnGeom(f"p{page_index}-R", page_index, "R", right),
    )
    seal_x = (frame.x - 6.0) if odd else (frame.right + 6.0)
    return PageFrame(
        page_index=page_index,
        width_mm=spec.width_mm,
        height_mm=spec.height_mm,
        frame_rect=frame,
        divider_x=round(divider_x, 6),
        seal_side="left" if odd else "right",
        seal_line_x=round(seal_x, 6),
        columns=cols,
    )


def objective_row_width(spec: PaperSpec, capacity: int) -> float:
    groups = max(0, (capacity - 1) // spec.objective_group_size)
    return (2 * spec.objective_side_band_mm
            + capacity * spec.objective_slot_width_mm
            + groups * spec.objective_group_gap_mm)


def objective_row_origin_x(column: ColumnGeom, spec: PaperSpec, capacity: int) -> float:
    inner = column.inner_rect
    width = objective_row_width(spec, capacity)
    return round(inner.x + (inner.w - width) / 2.0, 6)


def objective_question_center_x(spec: PaperSpec, x0: float, column_index: int) -> float:
    groups = column_index // spec.objective_group_size
    return round(x0 + spec.objective_side_band_mm
                 + (column_index + 0.5) * spec.objective_slot_width_mm
                 + groups * spec.objective_group_gap_mm, 6)


def objective_row_height(spec: PaperSpec, option_count: int) -> float:
    return spec.objective_row_height_4opt_mm + spec.objective_option_pitch_mm * (option_count - 4)


def objective_option_center_y(spec: PaperSpec, y0: float, option_index: int) -> float:
    return round(y0 + spec.objective_bubble_h_mm + 1.5 + spec.objective_option_pitch_mm * option_index
                 + (spec.objective_bubble_h_mm / 2.0 - 1.25), 6)


def objective_option_centers(spec: PaperSpec, y0: float, option_count: int) -> list[float]:
    # 规范 7.1.2：y0+8, y0+12, ...（四选项时）
    return [round(y0 + 8.0 + spec.objective_option_pitch_mm * j, 6) for j in range(option_count)]
