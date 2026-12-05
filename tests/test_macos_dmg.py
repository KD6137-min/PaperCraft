from PIL import Image

from tools.create_macos_dmg import HEIGHT, WIDTH, render_background


def test_dmg_background_has_retina_layout_and_visible_drag_arrow(tmp_path):
    for scale in (1, 2):
        path = tmp_path / f"background-{scale}x.png"
        render_background(path, scale=scale)
        with Image.open(path) as image:
            assert image.size == (WIDTH * scale, HEIGHT * scale)
            assert image.getpixel((175 * scale, 270 * scale)) == (255, 255, 255)
            assert image.getpixel((400 * scale, 266 * scale)) == (40, 125, 101)
            assert image.getpixel((50 * scale, 5 * scale)) == (40, 125, 101)
            assert image.getpixel((70 * scale, 450 * scale)) == (23, 76, 66)
