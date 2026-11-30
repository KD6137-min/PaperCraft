"""毫米坐标基础类型。所有布局坐标均为页面左上角原点的毫米浮点数。"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

MM_PER_PT = 25.4 / 72.0
PT_PER_MM = 72.0 / 25.4


def mm_to_pt(value_mm: float) -> float:
    return value_mm * PT_PER_MM


def pt_to_mm(value_pt: float) -> float:
    return value_pt * MM_PER_PT


def _r(value: float) -> float:
    """坐标序列化精度：1e-6 mm，足以消除浮点累计噪声。"""
    return round(float(value), 6)


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.w / 2.0, self.y + self.h / 2.0)

    @property
    def cx(self) -> float:
        return self.x + self.w / 2.0

    @property
    def cy(self) -> float:
        return self.y + self.h / 2.0

    def inset(self, dx: float, dy: float | None = None) -> "Rect":
        dy = dx if dy is None else dy
        return Rect(self.x + dx, self.y + dy, self.w - 2 * dx, self.h - 2 * dy)

    def translated(self, dx: float, dy: float) -> "Rect":
        return Rect(self.x + dx, self.y + dy, self.w, self.h)

    def contains_point(self, x: float, y: float, tol: float = 0.0) -> bool:
        return (self.x - tol <= x <= self.right + tol
                and self.y - tol <= y <= self.bottom + tol)

    def intersects(self, other: "Rect", gap: float = 0.0) -> bool:
        return not (self.right + gap <= other.x or other.right + gap <= self.x
                    or self.bottom + gap <= other.y or other.bottom + gap <= self.y)

    def intersection_area(self, other: "Rect") -> float:
        dx = min(self.right, other.right) - max(self.x, other.x)
        dy = min(self.bottom, other.bottom) - max(self.y, other.y)
        return max(0.0, dx) * max(0.0, dy)

    def is_valid(self) -> bool:
        return all(math.isfinite(v) for v in (self.x, self.y, self.w, self.h)) and self.w > 0 and self.h > 0

    def to_dict(self) -> dict[str, float]:
        return {"x": _r(self.x), "y": _r(self.y), "w": _r(self.w), "h": _r(self.h)}

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "Rect":
        return Rect(float(d["x"]), float(d["y"]), float(d["w"]), float(d["h"]))

    @staticmethod
    def around(cx: float, cy: float, w: float, h: float) -> "Rect":
        return Rect(cx - w / 2.0, cy - h / 2.0, w, h)


def center_dict(rect: Rect) -> list[float]:
    cx, cy = rect.center
    return [_r(cx), _r(cy)]
