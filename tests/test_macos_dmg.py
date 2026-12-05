from PIL import Image

from tools.create_macos_dmg import HEIGHT, WIDTH, render_background


def test_dmg_background_has_retina_layout_and_visible_drag_arrow(tmp_path):
    for scale in (1, 2):
        path = tmp_path / f"background-{scale}x.png"
        render_background(path, scale=scale)
        with Image.open(path) as image:
            assert image.size == (WIDTH * scale, HEIGHT * scale)
            left = image.getpixel((20 * scale, 250 * scale))
            right = image.getpixel((800 * scale, 250 * scale))
            assert left[2] > left[0]
            assert right[0] > left[0]
            assert image.getpixel((394 * scale, 280 * scale)) == (255, 255, 255)
