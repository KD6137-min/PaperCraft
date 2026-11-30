"""正式导出编排：校验 -> 矢量 PDF -> 坐标清单 -> 原子发布。"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.layout.types import LayoutResult, ValidationIssue

from .manifest_export import build_manifest, manifest_bytes, validate_manifest
from .pdf_export import PdfExportResult, _fix_mediabox, _temp_path, _verify, _write_pdf


class ExportBlocked(RuntimeError):
    def __init__(self, issues: list[ValidationIssue]):
        super().__init__("布局存在错误，禁止导出。")
        self.issues = issues


class ExportWarningRequired(RuntimeError):
    def __init__(self, issues: list[ValidationIssue]):
        super().__init__("存在需要确认的警告。")
        self.issues = issues


@dataclass
class ExportBundle:
    layout: LayoutResult
    pdf: PdfExportResult
    manifest_path: Path | None = None
    manifest: dict[str, Any] | None = None
    warnings: list[ValidationIssue] = field(default_factory=list)


def _check(layout: LayoutResult, allow_warnings: bool) -> None:
    if layout.errors:
        raise ExportBlocked(layout.errors)
    if layout.warnings and not allow_warnings:
        raise ExportWarningRequired(layout.warnings)


def _prepare_pdf(layout: LayoutResult, target: Path) -> tuple[Path, PdfExportResult]:
    tmp = _temp_path(target)
    try:
        _write_pdf(layout, tmp)
        _fix_mediabox(tmp, layout.project.paper_spec.width_mm,
                      layout.project.paper_spec.height_mm)
        result = _verify(tmp, layout)
        return tmp, result
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def export_pdf_only(layout: LayoutResult, pdf_path: str | os.PathLike[str], *,
                    allow_warnings: bool = False) -> ExportBundle:
    _check(layout, allow_warnings)
    target = Path(pdf_path)
    tmp, result = _prepare_pdf(layout, target)
    try:
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    result.path = target
    return ExportBundle(layout=layout, pdf=result, warnings=list(layout.warnings))


def export_pdf_and_manifest(layout: LayoutResult, pdf_path: str | os.PathLike[str],
                            manifest_path: str | os.PathLike[str] | None = None, *,
                            allow_warnings: bool = False) -> ExportBundle:
    _check(layout, allow_warnings)
    target = Path(pdf_path)
    manifest_target = Path(manifest_path) if manifest_path else target.with_suffix(".layout.json")
    tmp_pdf, result = _prepare_pdf(layout, target)
    fd, tmp_json_name = tempfile.mkstemp(prefix=f".{manifest_target.stem}.",
                                         suffix=".tmp.json", dir=manifest_target.parent)
    os.close(fd)
    tmp_json = Path(tmp_json_name)
    try:
        manifest = build_manifest(layout, pdf_sha256=result.sha256,
                                  pdf_file_name=target.name,
                                  font_families=result.font_names)
        errors = validate_manifest(manifest)
        if errors:
            raise RuntimeError("清单校验失败：" + "；".join(errors[:5]))
        tmp_json.write_bytes(manifest_bytes(manifest))
        # 先发布 PDF，再发布清单；任一步失败都不会留下相互不匹配的成套文件
        os.replace(tmp_pdf, target)
        os.replace(tmp_json, manifest_target)
    except Exception:
        tmp_pdf.unlink(missing_ok=True)
        tmp_json.unlink(missing_ok=True)
        raise
    result.path = target
    return ExportBundle(layout=layout, pdf=result, manifest_path=manifest_target,
                        manifest=manifest, warnings=list(layout.warnings))
