"""Verify the printed code independently of its encoder, at scan resolution."""
import fitz
import pytest
from PIL import Image
import zxingcpp

from app.model.project import Project
from web.server import parse_project
from web.layout import build_layout
from web.cut_qr import decode_manifest, encode_layout, first_page_qr
from web.presentation import web_pdf_bytes


def test_printed_qr_contains_all_subjective_corners_and_only_appears_on_first_page(qapp, tmp_path):
    project = parse_project(Project.default().to_dict())
    layout = build_layout(project)
    qr = first_page_qr(layout)
    with fitz.open(stream=web_pdf_bytes(layout), filetype="pdf") as pdf:
        for index, page in enumerate(pdf):
            pixmap = page.get_pixmap(dpi=300, colorspace=fitz.csGRAY)
            image = Image.frombytes("L", (pixmap.width, pixmap.height), pixmap.samples)
            codes = zxingcpp.read_barcodes(image)
            assert len(codes) == (1 if index == 0 else 0)
            if index == 0:
                assert codes[0].text == qr.payload
                decoded = decode_manifest(codes[0].text)
    assert decoded["page_count"] == layout.page_count
    assert decoded["paper_mm"] == [364, 257]
    expected = []
    for page in layout.pages:
        for block in page.subjective_blocks:
            expected.append((block, block.page_index, 0, block.rect))
            if block.continuation_rect:
                expected.append((block, block.continuation_page_index, 1, block.continuation_rect))
    assert len(decoded["segments"]) == len(expected)
    for actual, (block, page, part, rect) in zip(decoded["segments"], expected):
        assert (actual["major"], actual["minor"], actual["page"], actual["part"]) == (
            block.major_index, block.minor_number, page, part)
        corners = [(rect.x, rect.y), (rect.right, rect.y),
                   (rect.right, rect.bottom), (rect.x, rect.bottom)]
        for a, b in zip(actual["corners_mm"], corners):
            assert a == pytest.approx(b, abs=.051)


def test_qr_changes_with_geometry_and_survives_project_save(qapp):
    project = parse_project(Project.default().to_dict())
    first = encode_layout(build_layout(project))
    project.subjective_questions[0].height_mm += 10
    updated = encode_layout(build_layout(project))
    assert updated != first
    assert encode_layout(build_layout(parse_project(project.to_dict()))) == updated
    assert decode_manifest(first)["layout_id"] != decode_manifest(updated)["layout_id"]
    with pytest.raises(ValueError):
        decode_manifest(updated[:-5])


def test_qr_printed_below_scan_anchors_without_covering_seal(qapp):
    layout = build_layout(parse_project(Project.default().to_dict()))
    qr = first_page_qr(layout)
    assert qr.rect.right == pytest.approx(layout.pages[0].frame.seal_line_x - 1)
    assert qr.rect.w > 30
    for marker in layout.pages[0].markers:
        if marker.role in {"page_corner", "page_direction"}:
            rect = marker.rect
            assert (qr.rect.right < rect.x or qr.rect.x > rect.right or
                    qr.rect.bottom < rect.y or qr.rect.y > rect.bottom)
    assert qr.module_mm >= .25
