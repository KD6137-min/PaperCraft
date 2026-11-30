"""导出 PDF 的扫描几何验证工具。

流程：300 DPI 渲染 -> 可选模拟旋转/缩放/透视/裁边 -> 检测四角全局标记并求
Homography -> 按预期位置搜索局部标记 -> 报告残差；标记缺失、数量错误、歧义或
残差超限时明确失败，不以“最近黑点”强行替代。
"""
from __future__ import annotations

import io
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import fitz
import numpy as np
from PIL import Image, ImageDraw

MM_PER_INCH = 25.4


@dataclass
class Detection:
    cx: float
    cy: float
    w: float
    h: float
    fill: float
    score: float


@dataclass
class ScanReport:
    ok: bool
    message: str
    dpi: int
    page_index: int
    corner_residual_mm: float = 0.0
    max_residual_mm: float = 0.0
    mean_residual_mm: float = 0.0
    markers_checked: int = 0
    failed_markers: list[str] = field(default_factory=list)
    residuals: dict[str, float] = field(default_factory=dict)
    homography: list[list[float]] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "message": self.message,
            "dpi": self.dpi,
            "page_index": self.page_index,
            "corner_residual_mm": round(self.corner_residual_mm, 4),
            "max_residual_mm": round(self.max_residual_mm, 4),
            "mean_residual_mm": round(self.mean_residual_mm, 4),
            "markers_checked": self.markers_checked,
            "failed_markers": list(self.failed_markers),
            "max_residual_by_marker": self.residuals,
            "homography": self.homography,
        }


def render_pdf_page(pdf_path: str | Path, page_index: int = 1, dpi: int = 300) -> np.ndarray:
    doc = fitz.open(str(pdf_path))
    try:
        if not (1 <= page_index <= doc.page_count):
            raise ValueError(f"PDF 只有 {doc.page_count} 页，无法读取第 {page_index} 页。")
        pix = doc[page_index - 1].get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
        img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("L")
    finally:
        doc.close()
    return np.array(img)


def _homography_from_points(src: np.ndarray, dst: np.ndarray) -> np.ndarray | None:
    rows = []
    for (x, y), (u, v) in zip(src, dst):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y, -u])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y, -v])
    a = np.asarray(rows, dtype=float)
    try:
        _, _, vt = np.linalg.svd(a)
    except np.linalg.LinAlgError:
        return None
    h = vt[-1].reshape(3, 3)
    if abs(h[2, 2]) < 1e-12:
        return None
    return h / h[2, 2]


def apply_homography(h: np.ndarray, points: np.ndarray) -> np.ndarray:
    pts = np.asarray(points, dtype=float)
    ones = np.ones((pts.shape[0], 1))
    p = np.hstack([pts, ones]) @ h.T
    return p[:, :2] / p[:, 2:3]


def _components(mask: np.ndarray) -> list[Detection]:
    """8 邻域连通域（窗口很小，用显式栈避免递归）。"""
    h, w = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    comps: list[Detection] = []
    ys, xs = np.where(mask)
    for sy, sx in zip(ys.tolist(), xs.tolist()):
        if seen[sy, sx]:
            continue
        stack = [(sy, sx)]
        seen[sy, sx] = True
        minx = maxx = sx
        miny = maxy = sy
        area = 0
        sumx = sumy = 0.0
        while stack:
            y, x = stack.pop()
            area += 1
            sumx += x
            sumy += y
            minx = min(minx, x); maxx = max(maxx, x)
            miny = min(miny, y); maxy = max(maxy, y)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    ny, nx = y + dy, x + dx
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
        bw = maxx - minx + 1
        bh = maxy - miny + 1
        fill = area / float(bw * bh)
        comps.append(Detection(cx=sumx / area, cy=sumy / area, w=float(bw),
                               h=float(bh), fill=fill, score=0.0))
    return comps


def detect_block(gray: np.ndarray, cx: float, cy: float, w_mm: float, h_mm: float,
                 px_per_mm: float, search_mm: float = 1.2,
                 threshold: int = 100) -> tuple[Detection | None, bool]:
    """在预期中心附近搜索矩形黑块；返回 (最佳候选, 是否歧义)。"""
    half_x = w_mm / 2.0 + search_mm
    half_y = h_mm / 2.0 + search_mm
    x0 = max(0, int((cx - half_x) * px_per_mm))
    x1 = min(gray.shape[1], int((cx + half_x) * px_per_mm) + 1)
    y0 = max(0, int((cy - half_y) * px_per_mm))
    y1 = min(gray.shape[0], int((cy + half_y) * px_per_mm) + 1)
    if x1 - x0 < 3 or y1 - y0 < 3:
        return None, False
    sub = gray[y0:y1, x0:x1]
    mask = sub < threshold
    comps = _components(mask)
    if not comps:
        return None, False
    expected_w = max(1.0, w_mm * px_per_mm)
    expected_h = max(1.0, h_mm * px_per_mm)
    candidates: list[Detection] = []
    for c in comps:
        area = c.w * c.h
        if area < 0.25 * expected_w * expected_h:
            continue
        size_err = abs(c.w / expected_w - 1.0) + abs(c.h / expected_h - 1.0)
        if size_err > 0.55:
            continue
        if c.fill < 0.45:
            continue
        dist_mm = math.hypot((c.cx + x0) / px_per_mm - cx,
                             (c.cy + y0) / px_per_mm - cy)
        if dist_mm > search_mm + max(w_mm, h_mm) / 2.0:
            continue
        c.score = size_err + 0.35 * (dist_mm / max(search_mm, 0.1))
        c.cx = (c.cx + x0) / px_per_mm
        c.cy = (c.cy + y0) / px_per_mm
        c.w = c.w / px_per_mm
        c.h = c.h / px_per_mm
        candidates.append(c)
    if not candidates:
        return None, False
    candidates.sort(key=lambda c: c.score)
    ambiguous = len(candidates) > 1 and (candidates[1].score - candidates[0].score) < 0.08
    return candidates[0], ambiguous


def synthetic_scan(gray: np.ndarray, *, angle_deg: float = 2.0, scale: float = 1.02,
                   perspective: float = 0.01, crop_mm: float = 2.0,
                   dpi: int = 300, fill: int = 255) -> tuple[np.ndarray, np.ndarray, tuple[int, int]]:
    """对整页栅格施加旋转/缩放/轻微透视/裁边，返回 (图像, 正变换, 输出尺寸)。

    H 将原始页面像素坐标映射到输出图像像素坐标。
    """
    h, w = gray.shape
    cx, cy = w / 2.0, h / 2.0
    theta = math.radians(angle_deg)
    cos, sin = math.cos(theta), math.sin(theta)
    # 透视项按页面尺寸归一化，保证不同 DPI 下效果一致
    g = perspective * 0.00004
    hh = perspective * 0.00002
    rot = np.array([[scale * cos, -scale * sin, 0.0],
                    [scale * sin, scale * cos, 0.0],
                    [g, hh, 1.0]], dtype=float)
    to_center = np.array([[1, 0, -cx], [0, 1, -cy], [0, 0, 1]], dtype=float)
    from_center = np.array([[1, 0, cx], [0, 1, cy], [0, 0, 1]], dtype=float)
    homography = from_center @ rot @ to_center
    # 扩大画布并平移，保证旋转/缩放后的整页（含页角标记）都在图中
    corners = np.array([[0, 0], [w, 0], [0, h], [w, h]], dtype=float)
    moved = apply_homography(homography, corners)
    pad = int(round(5.0 * dpi / MM_PER_INCH))
    min_x, min_y = moved.min(axis=0)
    max_x, max_y = moved.max(axis=0)
    out_w = int(math.ceil(max_x - min_x)) + 2 * pad
    out_h = int(math.ceil(max_y - min_y)) + 2 * pad
    shift = np.array([[1, 0, pad - min_x], [0, 1, pad - min_y], [0, 0, 1]], dtype=float)
    homography = shift @ homography
    out_size = (out_w, out_h)
    inv = np.linalg.inv(homography)
    coeffs = (inv[0, 0], inv[0, 1], inv[0, 2],
              inv[1, 0], inv[1, 1], inv[1, 2],
              inv[2, 0], inv[2, 1])
    img = Image.fromarray(gray).transform(out_size, Image.PERSPECTIVE, coeffs,
                                          resample=Image.BICUBIC, fillcolor=fill)
    crop_px = int(round(crop_mm * dpi / MM_PER_INCH))
    if crop_px > 0 and out_w > 2 * crop_px and out_h > 2 * crop_px:
        img = img.crop((crop_px, crop_px, out_w - crop_px, out_h - crop_px))
        shift2 = np.array([[1, 0, -crop_px], [0, 1, -crop_px], [0, 0, 1]], dtype=float)
        homography = shift2 @ homography
    return np.array(img), homography, img.size


def _corner_markers(page_manifest: dict) -> list[dict]:
    return [m for m in page_manifest["markers"] if m["role"] == "page_corner"]


def draw_overlay(gray: np.ndarray, page_manifest: dict, homography: np.ndarray,
                 detections: dict[str, Detection], out_path: str | Path,
                 dpi: int = 300) -> None:
    px = dpi / MM_PER_INCH
    rgb = Image.fromarray(gray).convert("RGB")
    draw = ImageDraw.Draw(rgb)

    def p(mx: float, my: float) -> tuple[float, float]:
        pt = apply_homography(homography, np.array([[mx * px, my * px]]))[0]
        return float(pt[0]), float(pt[1])

    for q in page_manifest["questions"]:
        r = q.get("answer_roi") or q["question_rect"]
        x0, y0 = p(r["x"], r["y"])
        x1, y1 = p(r["x"] + r["w"], r["y"] + r["h"])
        draw.rectangle((x0, y0, x1, y1), outline=(0, 120, 255))
        if "bubbles" in q:
            for bubble in q["bubbles"]:
                br = bubble["rect"]
                bx0, by0 = p(br["x"], br["y"])
                bx1, by1 = p(br["x"] + br["w"], br["y"] + br["h"])
                draw.rectangle((bx0, by0, bx1, by1), outline=(0, 170, 120))
    for b in page_manifest.get("boundaries", []):
        for seg in b.get("segments", []):
            x1, y1 = p(seg["x1"], seg["y1"])
            x2, y2 = p(seg["x2"], seg["y2"])
            draw.line((x1, y1, x2, y2), fill=(255, 140, 0), width=2)
    for m in page_manifest["markers"]:
        ex, ey = p(*m["center"])
        draw.ellipse((ex - 4, ey - 4, ex + 4, ey + 4), outline=(220, 0, 0), width=2)
        det = detections.get(m["id"])
        if det:
            dx, dy = det.cx * px, det.cy * px
            draw.line((dx - 6, dy, dx + 6, dy), fill=(0, 160, 0), width=1)
            draw.line((dx, dy - 6, dx, dy + 6), fill=(0, 160, 0), width=1)
    Image.fromarray(np.array(rgb)).save(out_path)
    _ = rgb


def verify_scan(pdf_path: str | Path, manifest: dict, *, page_index: int = 1,
                dpi: int = 300, tolerance_mm: float = 0.6,
                apply_transform: bool = True, angle_deg: float = 2.0,
                scale: float = 1.02, perspective: float = 0.01,
                crop_mm: float = 2.0, remove_marker_id: str | None = None,
                overlay_path: str | Path | None = None) -> ScanReport:
    page_manifest = manifest["pages"][page_index - 1]
    gray = render_pdf_page(pdf_path, page_index, dpi)
    px = dpi / MM_PER_INCH
    homography = np.eye(3)
    transform = np.eye(3)
    if apply_transform:
        gray, transform, _ = synthetic_scan(
            gray, angle_deg=angle_deg, scale=scale, perspective=perspective,
            crop_mm=crop_mm, dpi=dpi)
    # 模拟缺失标记：在变换后的图像上擦除该黑块
    if remove_marker_id:
        target = next((m for m in page_manifest["markers"] if m["id"] == remove_marker_id), None)
        if target is None:
            return ScanReport(False, f"清单中不存在标记 {remove_marker_id}", dpi, page_index)
        cx, cy = target["center"]
        pt = apply_homography(transform, np.array([[cx * px, cy * px]]))[0]
        w = target["rect"]["w"] * px * 1.2 + 6
        h = target["rect"]["h"] * px * 1.2 + 6
        img = Image.fromarray(gray)
        ImageDraw.Draw(img).rectangle((pt[0] - w / 2, pt[1] - h / 2,
                                       pt[0] + w / 2, pt[1] + h / 2), fill=255)
        gray = np.array(img)

    corners = _corner_markers(page_manifest)
    if len(corners) != 4:
        return ScanReport(False, f"清单页角标记数量为 {len(corners)}，应为 4", dpi, page_index)
    src_mm = []
    dst_px = []
    corner_residual = 0.0
    for m in corners:
        cx, cy = m["center"]
        rough = apply_homography(transform, np.array([[cx * px, cy * px]]))[0]
        det, ambiguous = detect_block(gray, rough[0] / px, rough[1] / px,
                                      m["rect"]["w"], m["rect"]["h"], px,
                                      search_mm=4.0)
        if det is None:
            return ScanReport(False, f"无法识别页角标记 {m['id']}（缺少或形状不符）",
                              dpi, page_index, failed_markers=[m["id"]])
        if ambiguous:
            return ScanReport(False, f"页角标记 {m['id']} 检测存在歧义", dpi, page_index,
                              failed_markers=[m["id"]])
        src_mm.append([cx, cy])
        dst_px.append([det.cx * px, det.cy * px])
        expected = apply_homography(transform, np.array([[cx * px, cy * px]]))[0]
        corner_residual = max(corner_residual,
                              math.hypot(det.cx - expected[0] / px, det.cy - expected[1] / px))
    homography = _homography_from_points(np.array(src_mm), np.array(dst_px))
    if homography is None:
        return ScanReport(False, "四角标记无法求解 Homography", dpi, page_index)

    detections: dict[str, Detection] = {}
    residuals: dict[str, float] = {}
    failed: list[str] = []
    ambiguous_ids: list[str] = []
    for m in page_manifest["markers"]:
        if m["role"] == "page_corner":
            continue
        if m["id"] == remove_marker_id:
            failed.append(m["id"])
            continue
        cx, cy = m["center"]
        expected_px = apply_homography(homography, np.array([[cx, cy]]))[0]
        expected_mm = expected_px / px
        det, ambiguous = detect_block(gray, expected_mm[0], expected_mm[1],
                                      m["rect"]["w"], m["rect"]["h"], px,
                                      search_mm=min(1.6, max(0.9, m["search_tolerance_mm"])))
        if det is None:
            failed.append(m["id"])
            continue
        if ambiguous:
            ambiguous_ids.append(m["id"])
            failed.append(m["id"])
            continue
        detections[m["id"]] = det
        residuals[m["id"]] = math.hypot(det.cx - expected_mm[0], det.cy - expected_mm[1])
        # 尺寸必须与清单一致，避免把邻近文字误认成标记
        if abs(det.w - m["rect"]["w"]) > max(0.35, m["rect"]["w"] * 0.3) or \
                abs(det.h - m["rect"]["h"]) > max(0.35, m["rect"]["h"] * 0.3):
            failed.append(m["id"])
    max_res = max(residuals.values(), default=0.0)
    mean_res = float(np.mean(list(residuals.values()))) if residuals else 0.0
    if overlay_path:
        draw_overlay(gray, page_manifest, homography, detections, overlay_path, dpi=dpi)
    if failed:
        msg = f"{len(failed)} 个标记缺失/歧义/尺寸异常：" + ", ".join(failed[:6])
        if len(failed) > 6:
            msg += " …"
        return ScanReport(False, msg, dpi, page_index, corner_residual, max_res, mean_res,
                          len(residuals), failed, residuals, homography.tolist())
    if max_res > tolerance_mm:
        return ScanReport(False, f"最大残差 {max_res:.3f} mm 超过阈值 {tolerance_mm:.2f} mm",
                          dpi, page_index, corner_residual, max_res, mean_res,
                          len(residuals), [], residuals, homography.tolist())
    return ScanReport(True, "扫描几何验证通过", dpi, page_index, corner_residual,
                      max_res, mean_res, len(residuals), [], residuals,
                      homography.tolist())
