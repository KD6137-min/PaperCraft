"""Render first-page QR examples and independently decode scan-sized images."""
from pathlib import Path
import json

import fitz
from PIL import Image, ImageFilter
import zxingcpp

from app.model.project import Project
from app.render.qtapp import ensure_qt_app
from web.server import parse_project
from web.layout import build_layout
from web.presentation import web_pdf_bytes
from web.cut_qr import first_page_qr, decode_manifest


def main():
    qt_app = ensure_qt_app()
    output = Path("build/web-smoke")
    output.mkdir(parents=True, exist_ok=True)
    results = []
    for name, count in (("default", 0), ("200-questions", 200)):
        data = Project.default().to_dict()
        if count:
            sample = data["subjective_questions"][0]
            data["subjective_questions"] = [dict(sample, id=f"bulk-{i}", height_mm=14,
                kind="fill", slot_page=None, slot_column=None) for i in range(count)]
        layout = build_layout(parse_project(data))
        qr = first_page_qr(layout)
        content = web_pdf_bytes(layout)
        (output / f"qr-{name}.pdf").write_bytes(content)
        mm = 72 / 25.4
        with fitz.open(stream=content, filetype="pdf") as pdf:
            pdf[0].get_pixmap(dpi=120).save(str(output / f"qr-{name}-page.png"))
            clip = fitz.Rect(0, 0, 55 * mm, 100 * mm)
            pix = pdf[0].get_pixmap(dpi=300, clip=clip, colorspace=fitz.csGRAY)
            image = Image.frombytes("L", (pix.width, pix.height), pix.samples)
            image.save(output / f"qr-{name}-detail.png")
            for label, scan in (("300dpi", image),
                                ("rotated-blurred", image.rotate(2, expand=True,
                                 fillcolor=255).filter(ImageFilter.GaussianBlur(.4)))):
                decoded = zxingcpp.read_barcodes(scan)
                assert len(decoded) == 1 and decoded[0].text == qr.payload, (name, label)
        manifest = decode_manifest(qr.payload)
        (output / f"qr-{name}-decoded.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        results.append({"case": name, "segments": len(manifest["segments"]),
                        "characters": len(qr.payload), "size_mm": qr.rect.w,
                        "module_mm": round(qr.module_mm, 3)})
    print(json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    main()
