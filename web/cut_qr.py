"""First-page, offline crop manifest. See docs/qr_protocol.md for PD1."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import struct
import zlib

import qrcode

from app.model.units import Rect

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"
HEADER = struct.Struct(">4sHHBHH16s")
SEGMENT = struct.Struct(">HHBBHHHH")


def _base45(data: bytes) -> str:
    out = []
    for index in range(0, len(data), 2):
        pair = data[index:index + 2]
        value = int.from_bytes(pair, "big")
        out.extend((ALPHABET[value % 45], ALPHABET[value // 45 % 45]))
        if len(pair) == 2:
            out.append(ALPHABET[value // 2025])
    return "".join(out)


def _unbase45(text: str) -> bytes:
    if len(text) % 3 == 1:
        raise ValueError("二维码数据长度有误。")
    out = bytearray()
    for index in range(0, len(text), 3):
        chunk = text[index:index + 3]
        value = sum(ALPHABET.index(char) * 45 ** power
                    for power, char in enumerate(chunk))
        length = 2 if len(chunk) == 3 else 1
        if value >= 256 ** length:
            raise ValueError("二维码编码有误。")
        out.extend(value.to_bytes(length, "big"))
    return bytes(out)


def encode_layout(layout) -> str:
    """Encode every final subjective rectangle, including continuation pieces."""
    segments = []
    for page in layout.pages:
        for block in page.subjective_blocks:
            pieces = [(block.page_index, 0, block.rect)]
            if getattr(block, "continuations", []):
                for number, segment in enumerate(block.continuations, 1):
                    r = segment["question_rect"]
                    pieces.append((segment["page_index"], number, Rect(r["x"], r["y"], r["w"], r["h"])))
            elif block.continuation_rect is not None:
                pieces.append((block.continuation_page_index, 1, block.continuation_rect))
            for page_index, part, rect in pieces:
                coords = [round(v * 10) for v in (rect.x, rect.y, rect.right, rect.bottom)]
                segments.append(SEGMENT.pack(block.major_index, block.minor_number,
                                             page_index, part, *coords))
    spec = layout.project.paper_spec
    raw = HEADER.pack(b"PDQ1", round(spec.width_mm * 10), round(spec.height_mm * 10),
                      len(layout.pages), round(spec.corner_marker_inset_mm * 10),
                      len(segments), bytes.fromhex(layout.layout_hash[:32]))
    return "PD1:" + _base45(zlib.compress(raw + b"".join(segments), 9))


def decode_manifest(text: str) -> dict:
    """Reference decoder for the grading tool; coordinates are in millimetres."""
    if not isinstance(text, str) or not text.startswith("PD1:") or len(text) > 10000:
        raise ValueError("不支持的答题卡二维码。")
    try:
        decoder = zlib.decompressobj()
        raw = decoder.decompress(_unbase45(text[4:]), 8192)
        if not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
            raise ValueError("二维码数据不完整或过长。")
        magic, width, height, pages, inset, count, digest = HEADER.unpack_from(raw)
        if (magic != b"PDQ1" or not 1 <= pages <= 30 or count > 400 or
                len(raw) != HEADER.size + count * SEGMENT.size):
            raise ValueError("二维码版式数据有误。")
        result = {"version": 1, "layout_id": digest.hex(), "page_count": pages,
                  "paper_mm": [width / 10, height / 10], "units": "mm",
                  "corner_centers_mm": [[inset / 10, inset / 10],
                      [(width - inset) / 10, inset / 10],
                      [(width - inset) / 10, (height - inset) / 10],
                      [inset / 10, (height - inset) / 10]], "segments": []}
        for offset in range(HEADER.size, len(raw), SEGMENT.size):
            major, minor, page, part, x1, y1, x2, y2 = SEGMENT.unpack_from(raw, offset)
            if not (major and minor and 1 <= page <= pages and part < pages * 2 and
                    0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
                raise ValueError("二维码题目坐标有误。")
            result["segments"].append({"major": major, "minor": minor,
                "page": page, "part": part,
                "corners_mm": [[x1 / 10, y1 / 10], [x2 / 10, y1 / 10],
                               [x2 / 10, y2 / 10], [x1 / 10, y2 / 10]]})
        return result
    except (struct.error, zlib.error, OverflowError) as exc:
        raise ValueError("二维码损坏或格式不正确。") from exc


@lru_cache(maxsize=32)
def _matrix(payload):
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4)
    qr.add_data(payload, optimize=0)
    try:
        qr.make(fit=True)
    except qrcode.exceptions.DataOverflowError as exc:
        raise ValueError("整卷切题坐标超过首页单个二维码容量，请减少题目分段后重试。") from exc
    return tuple(tuple(row) for row in qr.get_matrix())


@dataclass(frozen=True)
class CutQr:
    payload: str
    matrix: tuple
    rect: Rect

    @property
    def module_mm(self):
        return self.rect.w / len(self.matrix)


def first_page_qr(layout, payload: str | None = None) -> CutQr:
    payload = payload if payload is not None else encode_layout(layout)
    matrix = _matrix(payload)
    # Keep both top-left scan anchors and the perforated seal line clear.
    seal_x = layout.pages[0].frame.seal_line_x
    available = min(32.0, seal_x - 5.0)
    if available < 18:
        raise ValueError("首页密封区过窄，无法放置切题二维码；密封线距纸张左边缘至少需 23 mm。")
    return CutQr(payload, matrix, Rect(seal_x - available - 1.0, 14.0,
                                       available, available))
