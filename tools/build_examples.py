#!/usr/bin/env python3
"""生成示例项目、PDF、坐标清单与对齐叠加图。

用法：python tools/build_examples.py
输出：examples/*.jypaper / *.pdf / *.layout.json；docs/overlays/*.png 与报告。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app.export import export_pdf_and_manifest  # noqa: E402
from app.export.calibration import export_calibration_pdf  # noqa: E402
from app.layout import build_layout  # noqa: E402
from app.model.project import Project  # noqa: E402
from app.model.question import (  # noqa: E402
    DEFAULT_OPTION_LABELS, ObjectiveSection, SubjectiveQuestion, deterministic_question_id,
)
import base64  # noqa: E402
import io  # noqa: E402
from app.scan_geometry import verify_scan  # noqa: E402
from app.storage import save_project  # noqa: E402

EXAMPLES = ROOT / "examples"
OVERLAYS = ROOT / "docs" / "overlays"


def signal_project() -> Project:
    single_ids = [deterministic_question_id(f"sig-single-{i}") for i in range(20)]
    subjective = []
    for i in range(5):
        subjective.append(SubjectiveQuestion(
            deterministic_question_id(f"sig-fill-{i}"), "fill", 2.0, 14.0))
    for i, (score, height) in enumerate([(10, 60), (15, 70), (15, 80), (20, 90)]):
        subjective.append(SubjectiveQuestion(
            deterministic_question_id(f"sig-calc-{i}"), "calculation", float(score),
            float(height), "写出主要计算过程" if i == 0 else ""))
    return Project(
        school_name="中国民航飞行学院试卷",
        course_name="信号与系统 A",
        class_names="电子 2301-2307、导航 2301-2304",
        exam_duration_min=120,
        variant="A",
        target_total_score=100.0,
        objective_sections=[
            ObjectiveSection("single", single_ids, 1.5, list(DEFAULT_OPTION_LABELS["single"])),
            ObjectiveSection("multi", [], 3.0, list(DEFAULT_OPTION_LABELS["multi"])),
            ObjectiveSection("judge", [], 2.0, list(DEFAULT_OPTION_LABELS["judge"])),
        ],
        subjective_questions=subjective,
    )


def mixed_100_project() -> Project:
    p = Project.capacity_example(100, seed="mixed100")
    p.course_name = "100题客观+计算混合样卷"
    p.target_total_score = 150.0
    p.subjective_questions = [
        SubjectiveQuestion(deterministic_question_id("mixed-calc-0"), "calculation", 25.0, 90.0),
        SubjectiveQuestion(deterministic_question_id("mixed-calc-1"), "calculation", 25.0, 90.0),
    ]
    return p


def drag_project() -> Project:
    return Project(
        school_name="中国民航飞行学院试卷",
        course_name="主观题拖动演示",
        class_names="电子 2301",
        exam_duration_min=90,
        variant="A",
        target_total_score=100.0,
        objective_sections=[
            ObjectiveSection("single", [], 2.0, list(DEFAULT_OPTION_LABELS["single"])),
            ObjectiveSection("multi", [], 3.0, list(DEFAULT_OPTION_LABELS["multi"])),
            ObjectiveSection("judge", [], 2.0, list(DEFAULT_OPTION_LABELS["judge"])),
        ],
        subjective_questions=[
            SubjectiveQuestion(deterministic_question_id(f"drag-q{i}"), "calculation", 25.0, 50.0,
                               "拖动下方分隔线调整高度" if i == 0 else "")
            for i in range(4)
        ],
    )


def pagination_project() -> Project:
    ids = [deterministic_question_id(f"page-fill-{i}") for i in range(6)]
    questions = [SubjectiveQuestion(qid, "fill", 10.0, 30.0) for qid in ids]
    questions[3].start_new_page = True
    p = Project(
        school_name="中国民航飞行学院试卷",
        course_name="分页与空白页示例",
        class_names="电子 2301",
        exam_duration_min=90,
        variant="A",
        target_total_score=60.0,
        objective_sections=[
            ObjectiveSection("single", [], 2.0, list(DEFAULT_OPTION_LABELS["single"])),
            ObjectiveSection("multi", [], 3.0, list(DEFAULT_OPTION_LABELS["multi"])),
            ObjectiveSection("judge", [], 2.0, list(DEFAULT_OPTION_LABELS["judge"])),
        ],
        subjective_questions=questions,
        blank_pages=1,
    )
    return p


def stem_image_project() -> Project:
    from PIL import Image, ImageDraw
    buf = io.BytesIO()
    img = Image.new("RGB", (640, 320), "white")
    draw = ImageDraw.Draw(img)
    draw.rectangle((20, 40, 300, 260), outline="black", width=4)
    draw.line((300, 150, 520, 150), fill="black", width=4)
    draw.ellipse((520, 110, 600, 190), outline="black", width=4)
    draw.text((40, 280), "Example stem image", fill="black")
    img.save(buf, "PNG")
    q = SubjectiveQuestion(deterministic_question_id("stem-q0"), "calculation", 50.0, 90.0,
                           "题干图片可在题框内任意拖动")
    q.stem_image_data = base64.b64encode(buf.getvalue()).decode("ascii")
    q.stem_image_mime = "image/png"
    q.stem_rect = [20.0, 14.0, 90.0, 45.0]
    p = Project(
        school_name="中国民航飞行学院试卷",
        course_name="题干图片示例",
        class_names="电子 2301",
        exam_duration_min=90,
        variant="A",
        target_total_score=100.0,
        objective_sections=[
            ObjectiveSection("single", [], 2.0, list(DEFAULT_OPTION_LABELS["single"])),
            ObjectiveSection("multi", [], 3.0, list(DEFAULT_OPTION_LABELS["multi"])),
            ObjectiveSection("judge", [], 2.0, list(DEFAULT_OPTION_LABELS["judge"])),
        ],
        subjective_questions=[
            q,
            SubjectiveQuestion(deterministic_question_id("stem-q1"), "essay", 50.0, 90.0),
        ],
    )
    return p


def build_one(stem: str, project: Project, *, transformed_overlay: bool = False) -> dict:
    EXAMPLES.mkdir(exist_ok=True)
    OVERLAYS.mkdir(parents=True, exist_ok=True)
    layout = build_layout(project)
    if layout.errors:
        raise SystemExit(f"{stem} 布局错误：" + "；".join(i.message for i in layout.errors))
    save_project(project, EXAMPLES / f"{stem}.jypaper")
    bundle = export_pdf_and_manifest(layout, EXAMPLES / f"{stem}.pdf",
                                     OVERLAYS / f"{stem}.layout.json")
    manifest = json.loads(bundle.manifest_path.read_text(encoding="utf-8"))
    report = verify_scan(bundle.pdf.path, manifest, apply_transform=False, tolerance_mm=0.3,
                         dpi=300, overlay_path=OVERLAYS / f"{stem}_alignment.png")
    row = {
        "example": stem,
        "pages": bundle.pdf.page_count,
        "paper_mm": [bundle.pdf.width_mm, bundle.pdf.height_mm],
        "layout_hash": layout.layout_hash,
        "pdf_sha256": bundle.pdf.sha256,
        "counts": layout.counts,
        "alignment_ok": report.ok,
        "alignment_max_residual_mm": round(report.max_residual_mm, 4),
        "warnings": [i.message for i in layout.warnings],
    }
    if transformed_overlay:
        rep = verify_scan(bundle.pdf.path, manifest, angle_deg=2.0, scale=1.02,
                          perspective=0.01, crop_mm=2.0, tolerance_mm=0.6, dpi=300,
                          overlay_path=OVERLAYS / f"{stem}_scan_overlay.png")
        row["scan_simulation_ok"] = rep.ok
        row["scan_simulation_max_residual_mm"] = round(rep.max_residual_mm, 4)
    return row


def main() -> int:
    rows = []
    rows.append(build_one("信号与系统_A卷", signal_project(), transformed_overlay=True))
    rows.append(build_one("容量验收_100题", Project.capacity_example(100, seed="capacity100"),
                          transformed_overlay=True))
    rows.append(build_one("100题混合_客观加计算", mixed_100_project()))
    rows.append(build_one("主观题拖动示例", drag_project(), transformed_overlay=True))
    rows.append(build_one("分页与空白页示例", pagination_project()))
    rows.append(build_one("题干图片示例", stem_image_project()))
    calibration = export_calibration_pdf(EXAMPLES / "简阅_打印校准页.pdf")
    report = {"examples": rows, "calibration_page": str(calibration.relative_to(ROOT))}
    (OVERLAYS / "alignment_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for row in rows:
        print(f"{row['example']}: pages={row['pages']} markers={row['counts']['markers_total']} "
              f"align={row['alignment_ok']} max={row['alignment_max_residual_mm']}mm")
    print("calibration:", calibration)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
