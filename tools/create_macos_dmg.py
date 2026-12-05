"""Create a Finder-ready drag-to-Applications DMG without Finder automation."""
from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

WIDTH, HEIGHT = 820, 500
APP_NAME = "答题卡生成器.app"


def render_background(path: Path, *, scale: int = 1) -> None:
    """Draw a quiet blue gradient and chevrons behind Finder's real icons."""
    if scale not in (1, 2):
        raise ValueError("DMG background scale must be 1 or 2")
    s = scale
    image = Image.new("RGB", (WIDTH * s, HEIGHT * s))
    pixels = image.load()

    def blend(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
        return tuple(round(v * (1 - t) + w * t) for v, w in zip(a, b))

    # Three horizontal colour stops preserve the reference's blue-left,
    # airy-cyan-middle, soft-neutral-right composition.
    top = ((190, 224, 246), (174, 224, 247), (242, 242, 247))
    bottom = ((130, 158, 247), (157, 207, 244), (241, 241, 246))
    for y in range(HEIGHT * s):
        ty = y / (HEIGHT * s - 1)
        left, middle, right = (blend(a, b, ty) for a, b in zip(top, bottom))
        for x in range(WIDTH * s):
            tx = x / (WIDTH * s - 1)
            pixels[x, y] = blend(left, middle, tx * 2) if tx < 0.5 else blend(middle, right, (tx - 0.5) * 2)
    draw = ImageDraw.Draw(image)
    for x in (367, 415):
        points = ((x, 248), (x + 27, 280), (x, 312))
        for offset, colour, width in ((3, "#B5D4EB", 15), (0, "#FFFFFF", 8)):
            scaled = tuple((round(px * s), round((py + offset) * s)) for px, py in points)
            draw.line(scaled, fill=colour, width=width * s, joint="curve")
            radius = width * s // 2
            for px, py in (scaled[0], scaled[-1]):
                draw.ellipse((px - radius, py - radius, px + radius, py + radius), fill=colour)
    image.save(path, format="PNG", optimize=True)


def build_dmg(app: Path, output: Path) -> None:
    import dmgbuild

    app = app.resolve(strict=True)
    if app.name != APP_NAME or not app.is_dir():
        raise ValueError(f"请指定已构建的 {APP_NAME}")
    output = output.resolve()
    with tempfile.TemporaryDirectory(prefix="papercraft-dmg-background-") as temporary:
        background = Path(temporary) / "background.png"
        render_background(background)
        render_background(background.with_name("background@2x.png"), scale=2)
        dmgbuild.build_dmg(
            str(output),
            "答题卡生成器",
            settings={
                "format": "UDZO",
                "filesystem": "APFS",
                "files": [str(app)],
                "symlinks": {"Applications": "/Applications"},
                "background": str(background),
                "window_rect": ((120, 120), (WIDTH, HEIGHT)),
                "default_view": "icon-view",
                "icon_size": 128,
                "text_size": 14,
                "icon_locations": {APP_NAME: (225, 280), "Applications": (595, 280)},
                "show_toolbar": False,
                "show_status_bar": False,
                "show_sidebar": False,
            },
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="制作带拖拽安装引导的 macOS DMG")
    parser.add_argument("app", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build_dmg(args.app, args.output)


if __name__ == "__main__":
    main()
