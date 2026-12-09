"""Verify the printed code independently of its encoder, at scan resolution."""
import fitz
import json
import pytest
from PIL import Image
import zxingcpp

from app.model.project import Project
from web.server import parse_project
from web.layout import build_layout
from web.cut_qr import decode_manifest, encode_layout, first_page_qr
from web.presentation import web_pdf_bytes
from web.pdf_cut_manifest import ATTACHMENT_NAME, SCHEMA, read_cut_layout
from web.server import export_project_pdf


def test_printed_qr_contains_all_subjective_corners_and_only_appears_on_first_page(qapp, tmp_path):
    project = parse_project(Project.default().to_dict())
    layout = build_layout(project)
    qr = first_page_qr(layout)
    with fitz.open(stream=web_pdf_bytes(layout), filetype="pdf") as pdf:
        assert pdf.embfile_names() == [ATTACHMENT_NAME]
        embedded = read_cut_layout(pdf)
        assert embedded["schema"] == SCHEMA
        assert embedded["qr_payload"] == qr.payload
        assert embedded["layout"] == decode_manifest(qr.payload)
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


def test_web_and_desktop_pdf_exports_attach_current_layout(qapp):
    project = Project.default().to_dict()
    original = build_layout(parse_project(project))
    with fitz.open(stream=export_project_pdf(project, False), filetype="pdf") as pdf:
        first = read_cut_layout(pdf)
        assert first["qr_payload"] == encode_layout(original)
        assert first["layout"]["page_count"] == pdf.page_count
        assert len(first["layout"]["segments"]) > 0
        assert set(first) == {"schema", "qr_payload", "layout"}  # No answer key/student data.
    project["subjective_questions"][0]["height_mm"] += 10
    changed = build_layout(parse_project(project))
    with fitz.open(stream=export_project_pdf(project, False), filetype="pdf") as pdf:
        after = read_cut_layout(pdf)
        assert after["qr_payload"] == encode_layout(changed)
        assert after["layout"]["layout_id"] != first["layout"]["layout_id"]


def test_pdf_layout_attachment_rejects_mismatched_geometry_and_missing_data(qapp):
    layout = build_layout(parse_project(Project.default().to_dict()))
    with fitz.open(stream=web_pdf_bytes(layout), filetype="pdf") as pdf:
        attached = pdf.embfile_get(ATTACHMENT_NAME)
        document = json.loads(attached)
        document["layout"]["layout_id"] = "0" * 32
        pdf.embfile_del(ATTACHMENT_NAME)
        pdf.embfile_add(ATTACHMENT_NAME, json.dumps(document).encode("utf-8"))
        with pytest.raises(ValueError, match="不一致"):
            read_cut_layout(pdf)
    with fitz.open(stream=web_pdf_bytes(layout), filetype="pdf") as pdf:
        pdf[0].set_mediabox(fitz.Rect(0, 0, 100, 100))
        with pytest.raises(ValueError, match="尺寸"):
            read_cut_layout(pdf)
    with fitz.open() as pdf:
        pdf.new_page()
        assert read_cut_layout(pdf) is None
        pdf.embfile_add(ATTACHMENT_NAME, attached)
        with pytest.raises(ValueError, match="页数"):
            read_cut_layout(pdf)


def test_blank_page_export_uses_one_final_layout_in_print_and_attachment(qapp):
    project = Project.default().to_dict()
    project["blank_pages"] = 1
    layout = build_layout(parse_project(project))
    with fitz.open(stream=export_project_pdf(project, True), filetype="pdf") as pdf:
        attached = read_cut_layout(pdf)
        assert attached["layout"]["page_count"] == pdf.page_count == layout.page_count
        assert attached["qr_payload"] == first_page_qr(layout).payload
        pix = pdf[0].get_pixmap(dpi=300, colorspace=fitz.csGRAY)
        image = Image.frombytes('L', (pix.width, pix.height), pix.samples)
        # Other printed digits may be decoded as non-QR barcodes on macOS.
        # Require exactly one matching layout QR; ignore unrelated symbologies.
        qr_codes = [code.text for code in zxingcpp.read_barcodes(image)
                    if code.format == zxingcpp.BarcodeFormat.QRCode]
        assert qr_codes == [attached['qr_payload']]
        assert layout.pages[-1].blank is True

def test_export_refuses_to_attach_stale_payload(qapp):
    from web.pdf_cut_manifest import attach_cut_layout
    layout = build_layout(parse_project(Project.default().to_dict()))
    modified = Project.default().to_dict()
    modified["blank_pages"] = 1
    new_layout = build_layout(parse_project(modified))
    with fitz.open(stream=web_pdf_bytes(new_layout), filetype="pdf") as pdf:
        pdf.embfile_del(ATTACHMENT_NAME)
        with pytest.raises(ValueError, match="不一致"):
            attach_cut_layout(pdf, new_layout, qr_payload=first_page_qr(layout).payload)
