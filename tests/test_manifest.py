from __future__ import annotations

import copy
import json
import math
from pathlib import Path

import jsonschema
import pytest

from app.export.manifest_export import build_manifest, validate_manifest
from app.layout import build_layout
from app.model.project import Project

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema" / "layout.schema.json"


def _manifest(project: Project) -> dict:
    layout = build_layout(project)
    assert not layout.errors, [i.message for i in layout.errors]
    return build_manifest(layout, pdf_sha256="a" * 64, pdf_file_name="demo.pdf")


@pytest.fixture(scope="module")
def manifest() -> dict:
    return _manifest(Project.capacity_example(100))


def test_manifest_matches_schema(manifest: dict) -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema).validate(manifest)


def test_manifest_custom_validator_accepts(manifest: dict) -> None:
    assert validate_manifest(manifest) == []
    assert manifest["page_count"] == 1
    assert manifest["counts"]["objective_bubbles"] == 400
    assert manifest["counts"]["objective_question_anchors"] == 200
    assert manifest["counts"]["objective_row_anchors"] == 60
    page = manifest["pages"][0]
    assert len(page["questions"]) == 100
    assert len(page["markers"]) == 289
    assert page["student_id_region"]["digits"] == 11
    assert len(page["student_id_region"]["bubbles"]) == 110
    # 标记中心必须由矩形推导
    for marker in page["markers"]:
        r = marker["rect"]
        assert marker["center"] == [round(r["x"] + r["w"] / 2, 6),
                                    round(r["y"] + r["h"] / 2, 6)] or \
            abs(marker["center"][0] - (r["x"] + r["w"] / 2)) < 1e-5


def test_manifest_rejects_broken_reference(manifest: dict) -> None:
    broken = copy.deepcopy(manifest)
    broken["pages"][0]["markers"] = broken["pages"][0]["markers"][1:]
    errors = validate_manifest(broken)
    assert errors


def test_manifest_rejects_duplicate_ids(manifest: dict) -> None:
    broken = copy.deepcopy(manifest)
    m = broken["pages"][0]["markers"]
    m[1]["id"] = m[0]["id"]
    assert validate_manifest(broken)


def test_manifest_rejects_bubble_outside_question(manifest: dict) -> None:
    broken = copy.deepcopy(manifest)
    q = next(q for q in broken["pages"][0]["questions"] if q["type"] == "single_choice")
    q["bubbles"][0]["rect"]["x"] = q["question_rect"]["x"] - 1
    assert validate_manifest(broken)


def test_manifest_rejects_nan(manifest: dict) -> None:
    broken = copy.deepcopy(manifest)
    broken["pages"][0]["markers"][0]["rect"]["x"] = float("nan")
    errors = validate_manifest(broken)
    assert errors


def test_manifest_rejects_wrong_counts(manifest: dict) -> None:
    broken = copy.deepcopy(manifest)
    broken["counts"]["objective_bubbles"] += 1
    assert validate_manifest(broken)


def test_manifest_numbers_are_continuous(manifest: dict) -> None:
    numbers = [q["number"] for p in manifest["pages"] for q in p["questions"]]
    assert sorted(numbers) == list(range(1, len(numbers) + 1))


def test_manifest_marker_roles_and_ownership(manifest: dict) -> None:
    roles = {}
    for page in manifest["pages"]:
        for m in page["markers"]:
            roles.setdefault(m["role"], 0)
            roles[m["role"]] += 1
            assert m["owner_type"] in {"page", "objective_row", "objective_question",
                                       "boundary", "student_id"}
    assert roles["page_corner"] == 4
    assert roles["page_direction"] == 1
    assert roles["objective_question_anchor"] == 200
    assert roles["objective_row_anchor"] == 60
    assert roles["student_id_corner_anchor"] == 4
    assert roles["student_id_row_anchor"] == 20


def test_manifest_rejects_orphan_local_marker(manifest: dict) -> None:
    broken = copy.deepcopy(manifest)
    page = broken["pages"][0]
    template = next(m for m in page["markers"] if m["role"] == "objective_row_anchor")
    orphan = copy.deepcopy(template)
    orphan["id"] = "orphan-row-marker"
    orphan["owner_id"] = "no-such-row"
    page["markers"].append(orphan)
    broken["counts"]["markers_total"] += 1
    errors = validate_manifest(broken)
    assert any("orphan-row-marker" in e for e in errors)


def test_manifest_rejects_question_out_of_page(manifest: dict) -> None:
    broken = copy.deepcopy(manifest)
    q = broken["pages"][0]["questions"][0]
    q["question_rect"]["x"] = 360.0
    errors = validate_manifest(broken)
    assert errors
