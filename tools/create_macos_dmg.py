"""Create a Finder-ready drag-to-Applications DMG without Finder automation."""
from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 760, 500
APP_NAME = "答题卡生成器.app"


def _font_path() -> Path:
    for root in (Path.home() / "Library/Fonts", Path("/Library/Fonts")):
        candidate = root / "simhei.ttf"
        if candidate.is_file():
            return candidate
    return Path(__file__).resolve().parents[1] / "app/resources/fonts/DroidSansFallbackFull.ttf"


def render_background(path: Path, *, scale: int = 1) -> None:
    """Draw the installation instructions behind Finder's real file icons."""
    if scale not in (1, 2):
        raise ValueError("DMG background scale must be 1 or 2")
    s = scale
    image = Image.new("RGB", (WIDTH * s, HEIGHT * s))
    pixels = image.load()
    top, bottom = (248, 250, 247), (235, 244, 238)
    for y in range(HEIGHT * s):
        t = y / (HEIGHT * s - 1)
        color = tuple(round(a * (1 - t) + b * t) for a, b in zip(top, bottom))
        for x in range(WIDTH * s):
            pixels[x, y] = color
    draw = ImageDraw.Draw(image)
    font_file = str(_font_path())

    def f(size: int) -> ImageFont.FreeTypeFont:
        return ImageFont.truetype(font_file, size * s)

    def rect(box, *, fill, radius=0, outline=None, width=1):
        scaled = tuple(round(v * s) for v in box)
        draw.rounded_rectangle(scaled, radius=radius * s, fill=fill, outline=outline, width=width * s)

    def txt(x, y, value, *, size, fill, anchor="lt"):
        draw.text((x * s, y * s), value, font=f(size), fill=fill, anchor=anchor)

    # Brand strip and quiet paper motif frame the native Finder icons.
    draw.rectangle((0, 0, WIDTH * s, 7 * s), fill="#287D65")
    rect((46, 34, 224, 65), fill="#DDEFE4", radius=15)
    txt(62, 42, "PAPERCRAFT  /  macOS", size=13, fill="#236D55")
    txt(48, 80, "把答题卡生成器装进 Mac", size=32, fill="#173B36")
    txt(50, 128, "只需拖动一次，即可离线编辑和导出 PDF", size=15, fill="#60786E")
    for y, width in ((47, 54), (58, 42), (69, 49)):
        draw.line((662 * s, y * s, (662 + width) * s, y * s), fill="#BBD5C7", width=2 * s)

    # Cards deliberately leave the icon and Finder-provided filename areas clear.
    rect((50, 181, 291, 365), fill="#DCE9DF", radius=22)
    rect((50, 176, 291, 360), fill="#FFFFFF", radius=22, outline="#D6E6DB")
    rect((469, 181, 710, 365), fill="#DCE9DF", radius=22)
    rect((469, 176, 710, 360), fill="#FFFFFF", radius=22, outline="#D6E6DB")
    rect((69, 194, 107, 222), fill="#E2F1E7", radius=10)
    txt(88, 199, "01", size=13, fill="#236D55", anchor="mt")
    txt(119, 198, "选择应用", size=15, fill="#254A3E")
    rect((488, 194, 526, 222), fill="#E2F1E7", radius=10)
    txt(507, 199, "02", size=13, fill="#236D55", anchor="mt")
    txt(538, 198, "拖到文件夹", size=15, fill="#254A3E")

    txt(380, 218, "拖动安装", size=14, fill="#287D65", anchor="mt")
    draw.line((319 * s, 269 * s, 420 * s, 269 * s), fill="#CEE6D8", width=14 * s)
    draw.line((321 * s, 266 * s, 419 * s, 266 * s), fill="#287D65", width=7 * s)
    draw.polygon([(413 * s, 246 * s), (445 * s, 266 * s), (413 * s, 286 * s)], fill="#287D65")

    rect((50, 394, 710, 475), fill="#174C42", radius=18)
    rect((68, 413, 96, 441), fill="#287D65", radius=10)
    draw.line((75 * s, 427 * s, 80 * s, 432 * s, 89 * s, 421 * s), fill="#FFFFFF", width=3 * s, joint="curve")
    txt(112, 405, "将左侧应用拖到右侧 Applications", size=20, fill="#FFFFFF")
    txt(113, 439, "安装完成后，从“应用程序”中打开；首次启动可能需要安全确认。", size=13, fill="#CFE6D7")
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
                "icon_size": 100,
                "text_size": 13,
                "icon_locations": {APP_NAME: (171, 268), "Applications": (590, 268)},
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
