"""主观题分隔线拖动：一次几何更新同时修改相邻两题高度与全部关联 ROI。

拖动只在项目副本上预览；释放时由主窗口提交一次模型变更与一条撤销记录。
吸附步长固定 0.5 mm；缩放、DPI 通过场景逆变换换算为毫米。
"""
from __future__ import annotations

from dataclasses import dataclass

from app.layout import build_layout
from app.layout.types import LayoutResult
from app.model.project import Project

SNAP_MM = 0.5


@dataclass
class DragPreview:
    layout: LayoutResult
    text: str
    heights: dict[str, float]
    delta_mm: float


class DragSession:
    def __init__(self, project: Project, layout: LayoutResult, boundary_id: str):
        self.original_layout = layout
        self.boundary = layout.boundary_layout(boundary_id)
        if self.boundary is None or not self.boundary.draggable:
            raise ValueError("该分隔线不可拖动。")
        self.kind = self.boundary.drag_kind
        self.above_id = self.boundary.above_question_id
        self.below_id = self.boundary.below_question_id
        self.project = project.clone()
        self._heights = {q.id: float(q.height_mm) for q in self.project.subjective_questions}
        self._mins = {q.id: float(q.min_height_mm) for q in self.project.subjective_questions}
        page = layout.page_layout(self.boundary.page_index)
        self.column = page.frame.column("R" if self.boundary.column_id.endswith("-R") else "L")
        self._last_delta = 0.0
        self._last_layout = layout
        self._block_bottom = None
        for b in page.subjective_blocks:
            if b.question_id == (self.above_id or self.below_id):
                self._block_bottom = b.rect.bottom
                break

    def _snap(self, delta: float) -> float:
        return round(delta / SNAP_MM) * SNAP_MM

    def bounds(self) -> tuple[float, float]:
        if self.kind == "shared":
            if not self.above_id or not self.below_id:
                return 0.0, 0.0
            h1, h2 = self._heights[self.above_id], self._heights[self.below_id]
            lo = self._mins[self.above_id] - h1
            hi = h2 - self._mins[self.below_id]
            return min(lo, hi), max(lo, hi)
        if not self.above_id:
            return 0.0, 0.0
        h = self._heights[self.above_id]
        lo = self._mins[self.above_id] - h
        hi = self.column.content_bottom - float(self._block_bottom)
        return lo, max(lo, hi)

    def preview(self, delta_mm: float) -> DragPreview | None:
        lo, hi = self.bounds()
        delta = max(lo, min(hi, self._snap(delta_mm)))
        if abs(delta - self._last_delta) < 1e-9:
            return None
        self._last_delta = delta
        project = self.project.clone()
        by_id = {q.id: q for q in project.subjective_questions}
        if self.kind == "shared" and self.above_id and self.below_id:
            h1 = self._heights[self.above_id]
            h2 = self._heights[self.below_id]
            by_id[self.above_id].height_mm = h1 + delta
            by_id[self.below_id].height_mm = h2 - delta
            text = (f"上题 {h1:.1f}→{h1 + delta:.1f} mm　"
                    f"下题 {h2:.1f}→{h2 - delta:.1f} mm")
        elif self.above_id:
            h = self._heights[self.above_id]
            by_id[self.above_id].height_mm = h + delta
            text = f"本题高度 {h:.1f}→{h + delta:.1f} mm"
        else:
            return None
        project.touch()
        layout = build_layout(project)
        self._last_layout = layout
        heights = {self.above_id: by_id[self.above_id].height_mm}
        if self.below_id:
            heights[self.below_id] = by_id[self.below_id].height_mm
        return DragPreview(layout=layout, text=text, heights=heights, delta_mm=delta)

    @property
    def last_preview(self) -> LayoutResult:
        return self._last_layout

    def final_heights(self) -> dict[str, float]:
        if self.kind == "shared" and self.above_id and self.below_id:
            return {
                self.above_id: self._heights[self.above_id] + self._last_delta,
                self.below_id: self._heights[self.below_id] - self._last_delta,
            }
        if self.above_id:
            return {self.above_id: self._heights[self.above_id] + self._last_delta}
        return {}


class StemDragSession:
    """在最终题块范围内移动或等比缩放图片，释放时提交一次历史记录。"""

    def __init__(self, project: Project, layout: LayoutResult, question_id: str,
                 resize_handle: str | None = None):
        self.question_id = question_id
        if resize_handle not in (None, "nw", "ne", "sw", "se"):
            raise ValueError("未知的图片缩放手柄。")
        self.resize_handle = resize_handle
        self.original_layout = layout
        block = layout.question_layout(question_id)
        q = next((x for x in project.subjective_questions if x.id == question_id), None)
        if block is None or q is None or not q.has_stem_image \
                or block.stem_image_rect is None:
            raise ValueError("该题没有可拖动的题干图片。")
        self.block = block.rect
        self.original = project.clone()
        self.project = project.clone()
        image_rect = block.stem_image_rect
        self.start_rel = [image_rect.x - self.block.x, image_rect.y - self.block.y,
                          image_rect.w, image_rect.h]
        self._last_rect = list(self.start_rel)
        edited = next(v for v in self.project.subjective_questions if v.id == question_id)
        edited.stem_rect = list(self.start_rel)
        self._layout = layout

    def preview(self, dx: float, dy: float) -> LayoutResult | None:
        rel = self.start_rel
        w, h = rel[2], rel[3]
        if self.resize_handle:
            right = self.resize_handle.endswith("e")
            bottom = self.resize_handle.startswith("s")
            anchor_x = rel[0] if right else rel[0] + w
            anchor_y = rel[1] if bottom else rel[1] + h
            proposed_w = w + (dx if right else -dx)
            proposed_h = h + (dy if bottom else -dy)
            scale = (w * proposed_w + h * proposed_h) / (w * w + h * h)
            max_w = self.block.w - 2.0 - anchor_x if right else anchor_x - 2.0
            max_h = self.block.h - 2.0 - anchor_y if bottom else anchor_y - 2.0
            max_scale = min(max_w / w, max_h / h)
            min_scale = min(max_scale, max(2.0 / w, 2.0 / h))
            scale = max(min_scale, min(max_scale, scale))
            w, h = w * scale, h * scale
            x = anchor_x if right else anchor_x - w
            y = anchor_y if bottom else anchor_y - h
        else:
            x = max(2.0, min(rel[0] + dx, max(2.0, self.block.w - w - 2.0)))
            y = max(2.0, min(rel[1] + dy, max(2.0, self.block.h - h - 2.0)))
        rect = [round(value, 6) for value in (x, y, w, h)]
        if all(abs(a - b) < 1e-9 for a, b in zip(rect, self._last_rect)):
            return None
        self._last_rect = rect
        q = next((v for v in self.project.subjective_questions if v.id == self.question_id), None)
        q.stem_rect = list(rect)
        self.project.touch()
        self._layout = build_layout(self.project)
        return self._layout

    @property
    def last_layout(self) -> LayoutResult:
        return self._layout

    def final_rect(self) -> list[float] | None:
        q = next((v for v in self.project.subjective_questions if v.id == self.question_id), None)
        return list(q.stem_rect) if q and q.stem_rect else None
