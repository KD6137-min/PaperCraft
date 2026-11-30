"""打印校准测试页：验证 100% 原始尺寸打印、尺寸与黑块清晰度。"""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPageLayout, QPageSize, QPainter, QPen, QPdfWriter

from app import APP_NAME, APP_VERSION
from app.export.pdf_export import _fix_mediabox
from app.model.template_spec import PaperSpec
from app.model.units import PT_PER_MM
from app.render.qtapp import ensure_qt_app

U = 10.0


def _font(painter: QPainter, pt: float, bold: bool = False) -> QFont:
    from app.render.fonts import ensure_font_families
    dpi = painter.device().logicalDpiY() or 96.0
    f = QFont()
    f.setFamilies(ensure_font_families())
    f.setPointSizeF(max(0.05, pt * 25.4 * U / dpi))
    f.setBold(bold)
    return f


def _text(painter: QPainter, x: float, y: float, text: str, pt: float,
          align=Qt.AlignLeft | Qt.AlignVCenter, bold=False, width: float = 300) -> None:
    f = _font(painter, pt, bold)
    painter.setFont(f)
    painter.setPen(QPen(QColor(0, 0, 0)))
    fm = QFontMetricsF(f, painter.device())
    h = fm.height() / U
    painter.drawText(QRectF(x * U, (y - h / 2) * U, width * U, h * U), int(align), text)


def export_calibration_pdf(path: str | os.PathLike[str], spec: PaperSpec | None = None) -> Path:
    ensure_qt_app()
    spec = spec or PaperSpec()
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp.pdf")
    writer = QPdfWriter(os.fspath(tmp))
    writer.setResolution(1200)
    writer.setPageSize(QPageSize(QSizeF(spec.width_mm, spec.height_mm), QPageSize.Millimeter))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter)
    writer.setTitle("简阅 · 打印校准测试页")
    writer.setCreator(f"{APP_NAME} {APP_VERSION}")
    painter = QPainter(writer)
    try:
        k = writer.resolution() / 25.4 / U
        painter.scale(k, k)
        painter.setRenderHint(QPainter.Antialiasing, False)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(255, 255, 255))
        painter.drawRect(QRectF(0, 0, spec.width_mm * U, spec.height_mm * U))
        # 页框
        pen = QPen(QColor(0, 0, 0)); pen.setWidthF(spec.frame_line_width_mm * U)
        painter.setPen(pen); painter.setBrush(Qt.NoBrush)
        frame_x = spec.seal_width_mm
        frame_w = spec.width_mm - spec.seal_width_mm - spec.outer_margin_mm
        frame_h = spec.height_mm - spec.top_margin_mm - spec.bottom_margin_mm
        painter.drawRect(QRectF(frame_x * U, spec.top_margin_mm * U,
                                frame_w * U, frame_h * U))
        # 四角标记
        painter.setPen(Qt.NoPen); painter.setBrush(QColor(0, 0, 0))
        for cx, cy in ((8, 8), (spec.width_mm - 8, 8), (8, spec.height_mm - 8),
                       (spec.width_mm - 8, spec.height_mm - 8)):
            painter.drawRect(QRectF((cx - 2.5) * U, (cy - 2.5) * U, 5 * U, 5 * U))
        # 标尺
        x0, y0 = 50.0, 60.0
        pen = QPen(QColor(0, 0, 0)); pen.setWidthF(0.3 * U); painter.setPen(pen)
        painter.drawLine(x0 * U, y0 * U, (x0 + 100) * U, y0 * U)
        for i in range(11):
            x = x0 + i * 10
            h = 4 if i % 5 == 0 else 2
            painter.drawLine(x * U, y0 * U, x * U, (y0 - h) * U)
            _text(painter, x - 3, y0 - 7, str(i * 10), 7, Qt.AlignCenter, width=8)
        _text(painter, x0 + 50, y0 + 6, "下方标尺总长应为 100 mm", 9,
              Qt.AlignCenter, bold=True, width=100)
        # 黑块样张
        samples = [("5×5 页角", 5, 5), ("4×2.5 边界", 4, 2.5), ("3×1.5 行标", 3, 1.5),
                   ("1.2×1.6 题锚", 1.2, 1.6), ("4.2×2.5 填涂", 4.2, 2.5)]
        bx = 50.0
        _text(painter, bx, 90, "定位黑块样张（应清晰、无断线、无灰度）", 9, bold=True, width=160)
        for i, (label, w, h) in enumerate(samples):
            x = bx + i * 32
            painter.setBrush(QColor(0, 0, 0)); painter.setPen(Qt.NoPen)
            painter.drawRect(QRectF(x * U, 100 * U, w * U, h * U))
            _text(painter, x, 108, label, 7, width=32)
        # 说明
        lines = [
            "简阅 · 打印校准测试页",
            "1. 打印时选择“实际大小 / 100%”，不要选择“适合纸张/缩放”。",
            "2. 用直尺测量标尺：应为 100 mm；误差超过 0.5 mm 请检查打印缩放。",
            "3. 四角黑块与样张黑块应边缘清晰、颜色纯黑；扫描后应能被识别。",
            "4. 普通黑白激光打印即可；正式卷请勿使用彩色滤镜或省墨模式。",
        ]
        for i, line in enumerate(lines):
            _text(painter, 50, 130 + i * 10, line, 11 if i == 0 else 9,
                  width=280, bold=(i == 0))
        _text(painter, 50, 195, f"纸张：{spec.width_mm:g} × {spec.height_mm:g} mm　"
                               f"生成器版本 {APP_VERSION}", 8, width=280)
    finally:
        painter.end()
    try:
        _fix_mediabox(tmp, spec.width_mm, spec.height_mm)
        os.replace(tmp, target)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    return target
