from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import fitz
import numpy as np
import pytest
from PIL import Image

from app.export import ExportBlocked, ExportWarningRequired, export_pdf_and_manifest, export_pdf_only
from app.layout import build_layout
from app.model.project import Project
from app.model.units import PT_PER_MM

MM_PER_INCH = 25.4


def _gray_png(pdf_path: Path, dpi: int = 300) -> np.ndarray:
    doc = fitz.open(pdf_path)
    try:
        pix = doc[0].get_pixmap(dpi=dpi)
        img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("L")
    finally:
        doc.close()
    return np.array(img)


def _detect(gray: np.ndarray, marker: dict, dpi: int = 300) -> tuple[float, float, float, float] | None:
    r = marker["rect"]
    cx, cy = marker["center"]
    pad = 1.0 if marker["role"] == "page_corner" else 0.35
    mm = dpi / MM_PER_INCH
    x0 = max(0, int((cx - r["w"] / 2 - pad) * mm))
    x1 = min(gray.shape[1], int((cx + r["w"] / 2 + pad) * mm) + 1)
    y0 = max(0, int((cy - r["h"] / 2 - pad) * mm))
    y1 = min(gray.shape[0], int((cy + r["h"] / 2 + pad) * mm) + 1)
    sub = gray[y0:y1, x0:x1]
    ys, xs = np.where(sub < 100)
    if len(xs) < 4:
        return None
    return ((xs.mean() + x0) / mm, (ys.mean() + y0) / mm,
            (xs.max() - xs.min() + 1) / mm, (ys.max() - ys.min() + 1) / mm)


def test_capacity_pdf_geometry_manifest_and_alignment(tmp_path: Path, qapp) -> None:
    project = Project.capacity_example(100)
    layout = build_layout(project)
    pdf_path = tmp_path / "容量100.pdf"
    bundle = export_pdf_and_manifest(layout, pdf_path)
    assert bundle.pdf.page_count == 1
    assert bundle.pdf.width_mm == pytest.approx(364.0, abs=1e-6)
    assert bundle.pdf.height_mm == pytest.approx(257.0, abs=1e-6)
    doc = fitz.open(pdf_path)
    try:
        page = doc[0]
        assert page.rect.width / PT_PER_MM == pytest.approx(364.0, abs=0.01)
        assert page.rect.height / PT_PER_MM == pytest.approx(257.0, abs=0.01)
        assert not page.get_images(full=True)
        text = page.get_text()
        assert "中国民航飞行学院试卷" in text
        assert "第 1 页，共 1 页" in text
        fonts = [f[3] for f in page.get_fonts(full=True)]
        assert any(("SimSun" in name or "UMing" in name or "Song" in name) for name in fonts)
        assert any(("SimHei" in name or "Droid" in name or "Hei" in name) for name in fonts)
        assert any("Times" in name or "LiberationSerif" in name for name in fonts)
        assert "p1-global" not in text and "q-" not in text and "row-" not in text
    finally:
        doc.close()
    manifest = json.loads(bundle.manifest_path.read_text(encoding="utf-8"))
    assert manifest["pdf_sha256"] == hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    assert manifest["layout_hash"] == layout.layout_hash
    gray = _gray_png(pdf_path)
    worst = 0.0
    for marker in manifest["pages"][0]["markers"]:
        det = _detect(gray, marker)
        assert det is not None, marker["id"]
        mx, my, dw, dh = det
        cx, cy = marker["center"]
        err = ((mx - cx) ** 2 + (my - cy) ** 2) ** 0.5
        worst = max(worst, err)
        assert err <= 0.3, f"{marker['id']} center error {err:.3f} mm"
        assert abs(dw - marker["rect"]["w"]) <= 0.25, (marker["id"], dw)
        assert abs(dh - marker["rect"]["h"]) <= 0.25, (marker["id"], dh)
    assert worst <= 0.3


def test_default_project_two_pages_mirror(tmp_path: Path, qapp) -> None:
    project = Project.default()
    project.course_name = "信号与系统 A"
    layout = build_layout(project)
    bundle = export_pdf_and_manifest(layout, tmp_path / "default.pdf")
    assert bundle.pdf.page_count == 2
    doc = fitz.open(bundle.pdf.path)
    try:
        assert "第 1 页，共 2 页" in doc[0].get_text()
        assert "第 2 页，共 2 页" in doc[1].get_text()
        assert "信号与系统 A" in doc[0].get_text()
    finally:
        doc.close()
    manifest = json.loads(bundle.manifest_path.read_text(encoding="utf-8"))
    assert manifest["pages"][0]["page_frame"]["x"] == pytest.approx(36.0)
    assert manifest["pages"][1]["page_frame"]["x"] == pytest.approx(12.0)
    assert manifest["pages"][0]["seal"]["side"] == "left"
    assert manifest["pages"][1]["seal"]["side"] == "right"
    from app.scan_geometry import verify_scan
    report = verify_scan(bundle.pdf.path, manifest, page_index=2,
                         apply_transform=False, tolerance_mm=0.3, dpi=300)
    assert report.ok, report.message
    assert report.max_residual_mm <= 0.3


def test_warning_requires_confirmation(tmp_path: Path, qapp) -> None:
    project = Project.capacity_example(100)
    project.target_total_score = 120
    layout = build_layout(project)
    assert layout.warnings
    with pytest.raises(ExportWarningRequired):
        export_pdf_only(layout, tmp_path / "warn.pdf")
    bundle = export_pdf_only(layout, tmp_path / "warn.pdf", allow_warnings=True)
    assert bundle.pdf.path.exists()


def test_layout_errors_block_export(tmp_path: Path, qapp) -> None:
    project = Project.default()
    project.subjective_questions[0].height_mm = 300.0
    layout = build_layout(project)
    assert layout.errors
    with pytest.raises(ExportBlocked):
        export_pdf_only(layout, tmp_path / "blocked.pdf")
    assert not (tmp_path / "blocked.pdf").exists()


def test_pdf_and_manifest_published_without_temp_files(tmp_path: Path, qapp) -> None:
    layout = build_layout(Project.capacity_example(100))
    bundle = export_pdf_and_manifest(layout, tmp_path / "a.pdf")
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == ["a.layout.json", "a.pdf"]
    manifest = json.loads(bundle.manifest_path.read_text(encoding="utf-8"))
    assert manifest["pages"][0]["markers"][0]["center"]


def test_export_only_pdf(tmp_path: Path, qapp) -> None:
    layout = build_layout(Project.capacity_example(100))
    bundle = export_pdf_only(layout, tmp_path / "only.pdf")
    assert bundle.manifest_path is None
    assert bundle.pdf.path.exists()
    assert not (tmp_path / "only.layout.json").exists()


def test_even_page_has_no_name_student_area(tmp_path: Path, qapp) -> None:
    layout = build_layout(Project.default())
    bundle = export_pdf_only(layout, tmp_path / "no_name_even.pdf", allow_warnings=True)
    doc = fitz.open(bundle.pdf.path)
    try:
        even_text = doc[1].get_text()
        assert "姓名" not in even_text
        assert "班级" not in even_text
        odd_text = doc[0].get_text()
        assert "姓名" in odd_text and "班级" in odd_text
    finally:
        doc.close()


def test_judge_reminder_and_ab_options(tmp_path: Path, qapp) -> None:
    project = Project.default()
    project.set_objective_count("judge", 3)
    project.target_total_score = project.total_score
    project.touch()
    layout = build_layout(project)
    assert not layout.errors, [i.message for i in layout.errors]
    judge = [q for p in layout.pages for q in p.objective_questions if q.kind == "judge"]
    assert judge and all({b.value for b in q.bubbles} == {"A", "B"} for q in judge)
    bundle = export_pdf_only(layout, tmp_path / "judge.pdf", allow_warnings=True)
    doc = fitz.open(bundle.pdf.path)
    try:
        assert "若有判断题" in doc[0].get_text()
        assert "A 为“对”" in doc[0].get_text()
    finally:
        doc.close()
