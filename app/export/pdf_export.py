"""矢量 PDF 导出：QPdfWriter + 与预览共享的 draw_page。

- 1 mm = 72/25.4 pt，最终 MediaBox 精确为纸张毫米尺寸；
- 只做单位变换，不根据屏幕 DPI 重排；
- 不写入调试框、选中高亮、拖动提示或学生信息。
"""
from __future__ import annotations

import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

import fitz
from PySide6.QtCore import QMarginsF, QSizeF
from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter

from app import APP_NAME, APP_VERSION
from app.layout.types import LayoutResult
from app.model.units import PT_PER_MM
from app.render.draw_page import U, draw_page
from app.render.qtapp import ensure_qt_app

PDF_RESOLUTION_DPI = 1200
TARGET_EXACT_MEDIABOX = True


class PdfExportError(RuntimeError):
    pass


@dataclass
class PdfExportResult:
    path: Path
    sha256: str
    page_count: int
    width_mm: float
    height_mm: float
    text_probe_ok: bool
    font_names: list[str]


def _temp_path(target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{target.stem}.", suffix=".tmp.pdf", dir=target.parent)
    os.close(fd)
    return Path(name)


def _write_pdf(layout: LayoutResult, path: Path) -> None:
    ensure_qt_app()
    spec = layout.project.paper_spec
    writer = QPdfWriter(os.fspath(path))
    writer.setResolution(PDF_RESOLUTION_DPI)
    writer.setPageSize(QPageSize(QSizeF(spec.width_mm, spec.height_mm), QPageSize.Millimeter))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter)
    writer.setTitle(f"{layout.project.course_name}（{layout.project.variant} 卷）")
    writer.setCreator(f"{APP_NAME} {APP_VERSION}")
    painter = QPainter()
    if not painter.begin(writer):
        raise PdfExportError("无法创建 PDF 绘制设备。")
    try:
        scale = writer.resolution() / 25.4 / U
        for index, page in enumerate(layout.pages):
            if index:
                writer.newPage()
            painter.resetTransform()
            painter.scale(scale, scale)
            draw_page(painter, layout, page, preview=False, debug=False)
    finally:
        painter.end()


def _fix_mediabox(path: Path, width_mm: float, height_mm: float) -> None:
    """QPdfWriter 将页面量化为整数点；此处裁剪为精确毫米尺寸，保持左上角锚定。"""
    if not TARGET_EXACT_MEDIABOX:
        return
    doc = fitz.open(os.fspath(path))
    try:
        w_pt = width_mm * PT_PER_MM
        h_pt = height_mm * PT_PER_MM
        for page in doc:
            old_h = page.rect.height
            new_box = fitz.Rect(0, max(0.0, old_h - h_pt), w_pt, old_h)
            page.set_mediabox(new_box)
        fd, tmp_name = tempfile.mkstemp(prefix=".mediabox.", suffix=".pdf", dir=path.parent)
        os.close(fd)
        tmp = Path(tmp_name)
        doc.save(os.fspath(tmp), garbage=3, deflate=True, clean=True)
    finally:
        doc.close()
    os.replace(tmp, path)


def _verify(path: Path, layout: LayoutResult) -> PdfExportResult:
    spec = layout.project.paper_spec
    doc = fitz.open(os.fspath(path))
    try:
        if doc.page_count != layout.page_count:
            raise PdfExportError(f"PDF 页数 {doc.page_count} 与布局页数 {layout.page_count} 不一致。")
        for page in doc:
            w_mm = page.rect.width / PT_PER_MM
            h_mm = page.rect.height / PT_PER_MM
            if abs(w_mm - spec.width_mm) > 0.02 or abs(h_mm - spec.height_mm) > 0.02:
                raise PdfExportError(
                    f"PDF 页面尺寸 {w_mm:.3f}×{h_mm:.3f} mm 与纸张 "
                    f"{spec.width_mm:g}×{spec.height_mm:g} mm 不一致。")
            if page.get_images(full=True):
                raise PdfExportError("PDF 中包含位图，导出必须为纯矢量。")
        text = "".join(page.get_text() for page in doc)
        probe = layout.project.course_name.strip()
        text_ok = bool(probe) and probe in text
        font_names: list[str] = []
        for page in doc:
            for font in page.get_fonts(full=True):
                name = font[3]
                if name not in font_names:
                    font_names.append(name)
        if not font_names:
            raise PdfExportError("PDF 未包含任何字体。")
    finally:
        doc.close()
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return PdfExportResult(path=path, sha256=digest, page_count=layout.page_count,
                           width_mm=spec.width_mm, height_mm=spec.height_mm,
                           text_probe_ok=text_ok, font_names=font_names)


def export_pdf(layout: LayoutResult, target: str | os.PathLike[str]) -> PdfExportResult:
    target = Path(target)
    if layout.errors:
        raise PdfExportError("布局存在错误，禁止导出：" + "；".join(i.message for i in layout.errors[:5]))
    tmp = _temp_path(target)
    try:
        _write_pdf(layout, tmp)
        _fix_mediabox(tmp, layout.project.paper_spec.width_mm,
                      layout.project.paper_spec.height_mm)
        result = _verify(tmp, layout)
        os.replace(tmp, target)
        result.path = target
        return result
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
