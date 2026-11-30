from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.export import export_pdf_and_manifest
from app.layout import build_layout
from app.model.project import Project
from app.scan_geometry import verify_scan


@pytest.fixture(scope="module")
def exported(tmp_path_factory, qapp):
    tmp = tmp_path_factory.mktemp("scan")
    layout = build_layout(Project.capacity_example(100))
    bundle = export_pdf_and_manifest(layout, tmp / "scan.pdf")
    manifest = json.loads(bundle.manifest_path.read_text(encoding="utf-8"))
    return bundle.pdf.path, manifest


def test_ideal_raster_geometry(exported) -> None:
    pdf, manifest = exported
    report = verify_scan(pdf, manifest, apply_transform=False, tolerance_mm=0.3, dpi=300)
    assert report.ok, report.message
    assert report.max_residual_mm <= 0.3
    assert report.markers_checked >= 280


def test_simulated_rotation_scale_perspective_crop(exported, tmp_path: Path) -> None:
    pdf, manifest = exported
    overlay = tmp_path / "overlay.png"
    report = verify_scan(pdf, manifest, angle_deg=2.0, scale=1.02, perspective=0.01,
                         crop_mm=2.0, tolerance_mm=0.6, dpi=300,
                         overlay_path=overlay)
    assert report.ok, report.message
    assert report.max_residual_mm <= 0.6
    assert report.corner_residual_mm <= 3.0
    assert overlay.exists() and overlay.stat().st_size > 10_000


def test_stronger_transform_still_registers(exported) -> None:
    pdf, manifest = exported
    report = verify_scan(pdf, manifest, angle_deg=4.0, scale=1.05, perspective=0.02,
                         crop_mm=5.0, tolerance_mm=0.6, dpi=300)
    assert report.ok, report.message


def test_missing_local_marker_fails_explicitly(exported) -> None:
    pdf, manifest = exported
    target = next(m["id"] for m in manifest["pages"][0]["markers"]
                  if m["role"] == "objective_row_anchor")
    report = verify_scan(pdf, manifest, remove_marker_id=target, tolerance_mm=0.6, dpi=300)
    assert not report.ok
    assert target in report.failed_markers


def test_missing_corner_marker_fails_before_homography(exported) -> None:
    pdf, manifest = exported
    report = verify_scan(pdf, manifest, remove_marker_id="p1-global-tl", dpi=300)
    assert not report.ok
    assert "页角" in report.message or "角" in report.message
