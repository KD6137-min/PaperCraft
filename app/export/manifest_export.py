"""正式坐标清单导出与独立校验。

清单是简阅后续切题/OMR 的唯一结构协议；坐标只从布局结果导出，
标记中心由实际绘制矩形推导，同一黑块只序列化一次。
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

from app import APP_VERSION, SCHEMA_VERSION
from app.layout.types import LayoutResult
from app.model.units import Rect

MANIFEST_SCHEMA_ID = "https://jianyue.local/schema/paper-layout-1.0.json"


def _rect_ok(r: dict[str, Any]) -> bool:
    return all(isinstance(r.get(k), (int, float)) and math.isfinite(r[k]) for k in ("x", "y", "w", "h"))


def build_manifest(layout: LayoutResult, *, pdf_sha256: str, pdf_file_name: str,
                   font_families: list[str] | None = None) -> dict[str, Any]:
    project = layout.project
    pages: list[dict[str, Any]] = []
    for page in layout.pages:
        questions: list[dict[str, Any]] = []
        for q in page.objective_questions:
            d = q.to_dict()
            d["page_index"] = page.page_index
            questions.append(d)
        for b in page.subjective_blocks:
            d = b.to_dict()
            d["page_index"] = page.page_index
            questions.append(d)
        questions.sort(key=lambda d: d["number"])
        page_dict = page.to_dict()
        page_dict.pop("objective_questions", None)
        page_dict.pop("subjective_blocks", None)
        page_dict["questions"] = questions
        page_dict["markers"] = [m.to_dict() for m in page.markers]
        page_dict["objective_rows"] = [r.to_dict() for r in page.objective_rows]
        page_dict["boundaries"] = [b.to_dict() for b in page.boundaries]
        page_dict["student_id_region"] = page.header.student.to_dict() if page.header else None
        pages.append(page_dict)
    return {
        "schema_version": SCHEMA_VERSION,
        "manifest_schema": MANIFEST_SCHEMA_ID,
        "generator": f"jypaper-designer {APP_VERSION}",
        "template_id": project.template_id,
        "project": {
            "school_name": project.school_name,
            "course_name": project.course_name,
            "class_names": project.class_names,
            "exam_duration_min": project.exam_duration_min,
            "variant": project.variant,
            "student_id_digits": project.student_digits,
            "student_handwrite_row": project.student_handwrite_row,
            "seal_line": project.seal_line,
            "show_score_table": project.show_score_table,
            "rows_per_line": project.layout_options.rows_per_line,
            "first_page_subjective_slack": project.layout_options.first_page_subjective_slack,
            "blank_pages": project.blank_pages,
        },
        "layout_revision": layout.layout_revision,
        "layout_hash": layout.layout_hash,
        "pdf_sha256": pdf_sha256,
        "pdf_file_name": pdf_file_name,
        "coordinate_system": "page_top_left_mm",
        "page_count": layout.page_count,
        "paper": {"width_mm": project.paper_spec.width_mm,
                  "height_mm": project.paper_spec.height_mm},
        "total_score": round(project.total_score, 6),
        "target_total_score": round(project.target_total_score, 6),
        "score_summary": [
            {"kind": k, "label": label, "count": count,
             "score_per_question": per, "subtotal": subtotal}
            for k, label, count, per, subtotal in project.section_summaries()
        ],
        "font_families": list(font_families) if font_families else [project.font_family],
        "counts": dict(layout.counts),
        "warnings": [i.to_dict() for i in layout.warnings],
        "pages": pages,
    }


def validate_manifest(doc: dict[str, Any]) -> list[str]:
    """独立清单校验器；返回错误字符串列表。"""
    errors: list[str] = []

    def err(msg: str) -> None:
        errors.append(msg)

    required = ["schema_version", "template_id", "layout_revision", "layout_hash",
                "pdf_sha256", "coordinate_system", "page_count", "pages"]
    for key in required:
        if key not in doc:
            err(f"缺少字段 {key}")
    if errors:
        return errors
    if doc["coordinate_system"] != "page_top_left_mm":
        err("coordinate_system 必须为 page_top_left_mm")
    if not isinstance(doc["layout_hash"], str) or len(doc["layout_hash"]) != 64:
        err("layout_hash 必须为 64 位 SHA-256")
    if not isinstance(doc["pdf_sha256"], str) or len(doc["pdf_sha256"]) != 64:
        err("pdf_sha256 必须为 64 位 SHA-256")
    pages = doc["pages"]
    if not isinstance(pages, list) or len(pages) != doc["page_count"]:
        err("page_count 与 pages 数量不一致")
        return errors
    seen_marker_ids: set[str] = set()
    seen_question_ids: set[str] = set()
    total_objective = 0
    total_bubbles = 0
    total_q_anchors = 0
    total_row_anchors = 0
    paper = doc.get("paper") or {}
    pw = float(paper.get("width_mm", 0))
    ph = float(paper.get("height_mm", 0))
    if pw <= 0 or ph <= 0:
        err("paper 尺寸无效")
    for page_index, page in enumerate(pages, start=1):
        if page.get("page_index") != page_index:
            err(f"第 {page_index} 页 page_index 不连续")
        if abs(float(page.get("width_mm", 0)) - pw) > 1e-6 or \
                abs(float(page.get("height_mm", 0)) - ph) > 1e-6:
            err(f"第 {page_index} 页尺寸与 paper 不一致")
        for key in ("page_frame", "markers", "objective_rows", "boundaries", "questions"):
            if key not in page:
                err(f"第 {page_index} 页缺少 {key}")
        marker_by_id: dict[str, dict[str, Any]] = {}
        for m in page.get("markers", []):
            mid = m.get("id")
            if not mid:
                err(f"第 {page_index} 页存在无 ID 标记")
                continue
            if mid in seen_marker_ids:
                err(f"标记 ID 重复：{mid}")
            seen_marker_ids.add(mid)
            marker_by_id[mid] = m
            rect = m.get("rect") or {}
            if not _rect_ok(rect):
                err(f"标记 {mid} 矩形无效")
                continue
            if rect["w"] <= 0 or rect["h"] <= 0:
                err(f"标记 {mid} 宽高必须为正")
            cx, cy = m.get("center") or [None, None]
            if cx is None or abs(cx - (rect["x"] + rect["w"] / 2)) > 1e-5 or \
                    abs(cy - (rect["y"] + rect["h"] / 2)) > 1e-5:
                err(f"标记 {mid} center 与 rect 不一致")
            if not (0 <= rect["x"] and 0 <= rect["y"] and
                    rect["x"] + rect["w"] <= pw + 1e-6 and
                    rect["y"] + rect["h"] <= ph + 1e-6):
                err(f"标记 {mid} 超出页面")
            if m.get("page_index") != page_index:
                err(f"标记 {mid} page_index 错误")
            if not m.get("role") or not m.get("owner_type") or not m.get("owner_id"):
                err(f"标记 {mid} 缺少 role/owner 信息")
        for b in page.get("boundaries", []):
            for mid in b.get("marker_ids", []):
                if mid not in marker_by_id:
                    err(f"边界 {b.get('id')} 引用未定义标记 {mid}")
            for seg in b.get("segments", []):
                if not all(isinstance(seg.get(k), (int, float)) for k in ("x1", "y1", "x2", "y2")):
                    err(f"边界 {b.get('id')} 线段无效")
                elif not (0 <= seg["x1"] <= pw and 0 <= seg["x2"] <= pw
                          and 0 <= seg["y1"] <= ph):
                    err(f"边界 {b.get('id')} 线段超出页面")
        for row in page.get("objective_rows", []):
            kids = row.get("question_ids", [])
            total_q_anchors += 2 * len(kids)
            expected = 2 * (len(row.get("option_labels", [])) + 2)
            if len(row.get("marker_ids", [])) != expected:
                err(f"横排 {row.get('id')} 侧标数 {len(row.get('marker_ids', []))} ≠ {expected}")
            total_row_anchors += len(row.get("marker_ids", []))
            for mid in row.get("marker_ids", []):
                if mid not in marker_by_id:
                    err(f"横排 {row.get('id')} 引用未定义标记 {mid}")
            rect = row.get("rect") or {}
            if not _rect_ok(rect):
                err(f"横排 {row.get('id')} 矩形无效")
            for cy in row.get("option_center_y", []):
                if not (rect["y"] <= cy <= rect["y"] + rect["h"]):
                    err(f"横排 {row.get('id')} 选项中心超出横排")
        if page.get("blank"):
            if page.get("questions") or page.get("objective_rows") or page.get("boundaries"):
                err(f"第 {page_index} 页标记为空白页但包含题目内容")
        page_referenced: set[str] = set()
        for row in page.get("objective_rows", []):
            page_referenced.update(row.get("marker_ids", []))
        for q in page.get("questions", []):
            page_referenced.update(q.get("marker_ids", []))
        row_ids = {r.get("id") for r in page.get("objective_rows", [])}
        question_ids_page = {q.get("question_id") for q in page.get("questions", [])}
        boundary_ids = {b.get("id") for b in page.get("boundaries", [])}
        for m in page.get("markers", []):
            ot, oid = m.get("owner_type"), m.get("owner_id")
            ok_owner = (
                (ot == "page" and oid == f"p{page_index}")
                or (ot == "objective_row" and oid in row_ids)
                or (ot == "objective_question" and oid in question_ids_page)
                or (ot == "boundary" and oid in boundary_ids)
                or (ot == "student_id" and str(oid).startswith(f"p{page_index}-sid"))
            )
            if not ok_owner:
                err(f"标记 {m.get('id')} 的 owner {ot}/{oid} 无法解析")
        for bnd in page.get("boundaries", []):
            page_referenced.update(bnd.get("marker_ids", []))
        student = page.get("student_id_region") or {}
        page_referenced.update(student.get("marker_ids", []))
        local_roles = {"objective_question_anchor", "objective_row_anchor",
                       "student_id_corner_anchor", "student_id_row_anchor",
                       "subjective_boundary_anchor"}
        for m in page.get("markers", []):
            if m.get("role") in local_roles and m.get("id") not in page_referenced:
                err(f"局部标记 {m.get('id')} 未被任何对象引用")
        frame = page.get("page_frame") or {}
        if _rect_ok(frame) and not (0 <= frame["x"] and 0 <= frame["y"]
                                    and frame["x"] + frame["w"] <= pw + 1e-6
                                    and frame["y"] + frame["h"] <= ph + 1e-6):
            err(f"第 {page_index} 页 page_frame 超出纸张")

        def check_in_page(rect: dict, label: str) -> None:
            if not _rect_ok(rect):
                return
            if rect["x"] < -1e-6 or rect["y"] < -1e-6 or \
                    rect["x"] + rect["w"] > pw + 1e-6 or rect["y"] + rect["h"] > ph + 1e-6:
                err(f"{label} 超出页面范围")

        for hdr in page.get("section_headers", []):
            hr = hdr.get("rect") or {}
            if not _rect_ok(hr):
                err(f"大题题头 {hdr.get('id')} 矩形无效")
            else:
                check_in_page(hr, f"大题题头 {hdr.get('id')} ")
        for row in page.get("objective_rows", []):
            check_in_page(row.get("rect") or {}, f"横排 {row.get('id')} ")
        for q in page.get("questions", []):
            qid = q.get("question_id")
            if not qid:
                err(f"第 {page_index} 页存在无 ID 题目")
                continue
            if qid in seen_question_ids:
                err(f"题目 ID 重复：{qid}")
            seen_question_ids.add(qid)
            if not isinstance(q.get("number"), int) or q["number"] < 1:
                err(f"题目 {qid} 编号无效")
            rect = q.get("question_rect") or {}
            if not _rect_ok(rect):
                err(f"题目 {qid} question_rect 无效")
            else:
                check_in_page(rect, f"题目 {qid} question_rect ")
            if q.get("column_id") not in [c.get("column_id") for c in page.get("columns", [])]:
                err(f"题目 {qid} column_id 无效")
            if q.get("type") in ("single_choice", "multi_choice", "true_false"):
                total_objective += 1
                bubbles = q.get("bubbles") or []
                total_bubbles += len(bubbles)
                if len(bubbles) < 2:
                    err(f"客观题 {qid} 填涂格不足")
                if len(q.get("marker_ids", [])) != 2:
                    err(f"客观题 {qid} 必须恰有 2 个逐题锚点")
                for mid in q.get("marker_ids", []):
                    if mid not in marker_by_id:
                        err(f"客观题 {qid} 引用未定义标记 {mid}")
                seen_vals = set()
                for bubble in bubbles:
                    if bubble.get("value") in seen_vals:
                        err(f"客观题 {qid} 选项值重复")
                    seen_vals.add(bubble.get("value"))
                    br = bubble.get("rect") or {}
                    if not _rect_ok(br):
                        err(f"客观题 {qid} 填涂格矩形无效")
                    elif not _rect_ok(rect) or not (
                            rect["x"] - 1e-6 <= br["x"] and br["x"] + br["w"] <= rect["x"] + rect["w"] + 1e-6
                            and rect["y"] - 1e-6 <= br["y"] and br["y"] + br["h"] <= rect["y"] + rect["h"] + 1e-6):
                        err(f"客观题 {qid} 填涂格超出题目列")
            else:
                roi = q.get("answer_roi") or {}
                if not _rect_ok(roi) or roi["w"] <= 0 or roi["h"] <= 0:
                    err(f"主观题 {qid} answer_roi 无效")
                if roi and rect and not (rect["x"] <= roi["x"] and rect["y"] <= roi["y"]
                                          and roi["x"] + roi["w"] <= rect["x"] + rect["w"] + 1e-6
                                          and roi["y"] + roi["h"] <= rect["y"] + rect["h"] + 1e-6):
                    err(f"主观题 {qid} answer_roi 超出题框")
                for bid in (q.get("top_boundary_id"), q.get("bottom_boundary_id")):
                    if bid not in {b.get("id") for b in page.get("boundaries", [])}:
                        err(f"主观题 {qid} 引用未定义边界 {bid}")
    for page in pages:
        student = page.get("student_id_region") or {}
        if student and student.get("rect"):
            check_in_page(student["rect"], f"第 {page.get('page_index')} 页学号区 ")
    counts = doc.get("counts") or {}
    total_markers = sum(len(p.get("markers", [])) for p in pages)
    if counts.get("markers_total", total_markers) != total_markers:
        err("counts.markers_total 与清单内容不一致")
    page_corners = sum(1 for p in pages for m in p.get("markers", [])
                       if m.get("role") == "page_corner")
    if page_corners != 4 * len(pages):
        err(f"每页应有 4 个页角标记，共 {4 * len(pages)}，实际 {page_corners}")
    directions = sum(1 for p in pages for m in p.get("markers", [])
                     if m.get("role") == "page_direction")
    if directions != len(pages):
        err(f"每页应有 1 个方向标记，共 {len(pages)}，实际 {directions}")
    total_student_rois = sum(len((p.get("student_id_region") or {}).get("bubbles", []))
                             for p in pages)
    if counts.get("student_id_rois", total_student_rois) != total_student_rois:
        err("counts.student_id_rois 与清单内容不一致")
    if counts.get("page_count", len(pages)) != len(pages):
        err("counts.page_count 与 pages 数量不一致")
    if counts.get("objective_questions") != total_objective:
        err("counts.objective_questions 与清单内容不一致")
    if counts.get("objective_bubbles") != total_bubbles:
        err("counts.objective_bubbles 与清单内容不一致")
    if counts.get("objective_question_anchors") != total_q_anchors:
        err("counts.objective_question_anchors 与清单内容不一致")
    if counts.get("objective_row_anchors") != total_row_anchors:
        err("counts.objective_row_anchors 与清单内容不一致")
    # 题目编号连续
    numbers = sorted(q["number"] for p in pages for q in p.get("questions", [])
                     if isinstance(q.get("number"), int))
    if numbers != list(range(1, len(numbers) + 1)):
        err("题目显示编号必须从 1 连续")
    return errors


def manifest_bytes(doc: dict[str, Any]) -> bytes:
    return (json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=False) + "\n").encode("utf-8")


def write_manifest_atomic(doc: dict[str, Any], path: str | Path) -> None:
    import os
    import tempfile
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.stem}.", suffix=".tmp.json", dir=path.parent)
    os.close(fd)
    tmp = Path(name)
    try:
        tmp.write_bytes(manifest_bytes(doc))
        os.replace(tmp, path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
