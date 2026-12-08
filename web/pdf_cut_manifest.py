"""Document-level PDF attachment containing the exact PD1 code printed on page one.

This is template geometry, not a student identity or an answer key. A scanned
paper has no PDF attachment; its printed QR and corner markers remain essential.
"""
from __future__ import annotations

import json

from app.model.units import PT_PER_MM
from web.cut_qr import decode_manifest, encode_layout

ATTACHMENT_NAME = "papercraft-cut-layout.json"
SCHEMA = "papercraft.pd1-cut-layout.v1"
MAX_ATTACHMENT_BYTES = 65536


def attach_cut_layout(document, layout, *, qr_payload: str | None = None) -> None:
    # The attachment uses exactly the payload drawn on the first page.
    payload = qr_payload if qr_payload is not None else encode_layout(layout)
    decoded = decode_manifest(payload)
    if decoded["layout_id"] != layout.layout_hash[:32].lower():
        raise ValueError("二维码版式编号与最终排版不一致。")
    if decoded["page_count"] != layout.page_count or decoded["page_count"] != document.page_count:
        raise ValueError("二维码、最终排版与导出的 PDF 页数不一致。")
    width_mm, height_mm = decoded["paper_mm"]
    if any(abs(page.rect.width / PT_PER_MM - width_mm) > .05 or
           abs(page.rect.height / PT_PER_MM - height_mm) > .05 for page in document):
        raise ValueError("导出的 PDF 页面尺寸与二维码版式信息不一致。")
    contents = json.dumps({"schema": SCHEMA, "qr_payload": payload,
                           "layout": decoded},
                          ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if len(contents) > MAX_ATTACHMENT_BYTES:
        raise ValueError("切题信息超过 PDF 附件大小限制。")
    document.embfile_add(ATTACHMENT_NAME, contents, filename=ATTACHMENT_NAME,
                         desc="答题卡版式与首页二维码切题数据（不含参考答案）")


def read_cut_layout(document) -> dict | None:
    """Return verified QR data from an original PDF, or None if absent.

    The attachment is not a signature or a substitute for scan registration.
    Consumers must still match layout_id, pages and physical page markers.
    """
    if ATTACHMENT_NAME not in document.embfile_names():
        return None
    contents = document.embfile_get(ATTACHMENT_NAME)
    if len(contents) > MAX_ATTACHMENT_BYTES:
        raise ValueError("PDF 切题信息附件过大。")
    try:
        data = json.loads(contents)
        if not isinstance(data, dict) or data.get("schema") != SCHEMA:
            raise ValueError("PDF 切题信息版本不受支持。")
        decoded = decode_manifest(data["qr_payload"])
        if decoded != data.get("layout") or decoded["page_count"] != document.page_count:
            raise ValueError("PDF 附件、二维码数据或页数不一致。")
        width_mm, height_mm = decoded["paper_mm"]
        if any(abs(page.rect.width / PT_PER_MM - width_mm) > .05 or
               abs(page.rect.height / PT_PER_MM - height_mm) > .05 for page in document):
            raise ValueError("PDF 页面尺寸与切题信息不一致。")
        return data
    except (UnicodeError, TypeError, KeyError, json.JSONDecodeError) as exc:
        raise ValueError("PDF 切题信息附件格式无效。") from exc
