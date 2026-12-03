"""Render the app logo to PNG and a multi-size Windows ICO file."""
from __future__ import annotations

import struct
from pathlib import Path

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer


ROOT = Path(__file__).resolve().parents[1]
RESOURCES = ROOT / "app" / "resources"
SIZES = (16, 24, 32, 48, 64, 128, 256)


def render_png(renderer: QSvgRenderer, size: int) -> bytes:
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise RuntimeError(f"Could not render {size}px icon")
    return bytes(data)


def main() -> None:
    app = QGuiApplication([])
    renderer = QSvgRenderer(str(RESOURCES / "app_icon.svg"))
    if not renderer.isValid():
        raise RuntimeError("Invalid app_icon.svg")
    images = [(size, render_png(renderer, size)) for size in SIZES]
    (RESOURCES / "app_icon.png").write_bytes(images[-1][1])

    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries = []
    for size, data in images:
        entries.append(struct.pack("<BBBBHHII", size % 256, size % 256,
                                   0, 0, 1, 32, len(data), offset))
        offset += len(data)
    (RESOURCES / "app_icon.ico").write_bytes(
        header + b"".join(entries) + b"".join(data for _, data in images))
    del app


if __name__ == "__main__":
    main()
