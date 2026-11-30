from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.layout import build_layout
from app.model.project import Project
from app.storage import ProjectFormatError, load_project, save_project


def test_roundtrip_preserves_model_and_layout(tmp_path: Path) -> None:
    project = Project.default()
    project.course_name = "信号与系统 A"
    project.class_names = "电子 2301-2307、导航 2301-2304"
    layout_before = build_layout(project)
    path = save_project(project, tmp_path / "示例.jypaper")
    loaded = load_project(path)
    assert loaded.to_dict() == project.to_dict()
    layout_after = build_layout(loaded)
    assert layout_after.layout_hash == layout_before.layout_hash
    assert layout_after.page_count == layout_before.page_count


def test_stable_question_ids_across_count_and_reorder(tmp_path: Path) -> None:
    project = Project.default()
    ids_before = [q.id for q in project.subjective_questions]
    project.set_objective_count("single", 25)
    project.set_objective_count("single", 15)
    project.move_subjective(0, 1)
    ids_after = {q.id for q in project.subjective_questions}
    assert ids_after == set(ids_before)
    path = save_project(project, tmp_path / "stable.jypaper")
    assert {q.id for q in load_project(path).subjective_questions} == ids_after


def test_save_adds_extension(tmp_path: Path) -> None:
    path = save_project(Project.default(), tmp_path / "paper")
    assert path.suffix == ".jypaper"
    assert path.exists()


def test_corrupt_json_reports_friendly_error(tmp_path: Path) -> None:
    path = tmp_path / "broken.jypaper"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ProjectFormatError):
        load_project(path)


def test_unsupported_schema_rejected(tmp_path: Path) -> None:
    data = Project.default().to_dict()
    data["schema_version"] = "9.9"
    path = tmp_path / "future.jypaper"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ProjectFormatError):
        load_project(path)


def test_missing_schema_migrates(tmp_path: Path) -> None:
    data = Project.default().to_dict()
    del data["schema_version"]
    path = tmp_path / "legacy.jypaper"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    project = load_project(path)
    assert project.schema_version == "1.0"


def test_save_is_atomic_and_leaves_no_temp(tmp_path: Path) -> None:
    save_project(Project.default(), tmp_path / "a.jypaper")
    leftovers = [p.name for p in tmp_path.iterdir() if p.suffix == ".tmp"]
    assert leftovers == []


def test_layout_hash_ignores_revision_and_ui(tmp_path: Path) -> None:
    project = Project.default()
    h1 = build_layout(project).layout_hash
    project.revision = 99  # 版本号变化但不改变几何
    h2 = build_layout(project).layout_hash
    assert h1 == h2
    # 保存/打开后仍一致
    path = save_project(project, tmp_path / "x.jypaper")
    assert build_layout(load_project(path)).layout_hash == h1
