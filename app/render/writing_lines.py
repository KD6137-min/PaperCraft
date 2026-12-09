"""Printable ruling for English writing blocks, in paper millimeters."""
from __future__ import annotations

from app.model.units import Rect

LINE_SPACING_MM = 8.0
LINE_INSET_MM = 2.0


def writing_line_segments(roi: Rect, *, header_bottom: float,
                          image: Rect | None = None) -> list[tuple[float, float, float]]:
    """Return (x1, y, x2); keep ruling clear of headers, edges and stem images."""
    left, right = roi.x + LINE_INSET_MM, roi.right - LINE_INSET_MM
    top = max(roi.y, header_bottom) + LINE_SPACING_MM
    bottom = roi.bottom - 1.0
    if right <= left or bottom < top:
        return []
    lines = []
    y = top
    while y <= bottom + 1e-6:
        spans = [(left, right)]
        if image and image.y - 1.5 <= y <= image.bottom + 1.5:
            cut_left, cut_right = image.x - 2.0, image.right + 2.0
            spans = [(left, min(right, cut_left)), (max(left, cut_right), right)]
        lines.extend((x1, round(y, 6), x2) for x1, x2 in spans if x2 - x1 >= 5.0)
        y += LINE_SPACING_MM
    return lines
