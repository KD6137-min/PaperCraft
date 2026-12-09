import base64
import io
import json
import zipfile

import pytest

from reference_workbench import BUNDLE_FORMAT, BUNDLE_SCHEMA_VERSION, WORKBENCH_VERSION
from reference_workbench.bundle import BundleError, build_bundle, project_questions, validate_bundle


PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def project():
    return {
        "schema_version": "1.0",
        "revision": 7,
        "school_name": "测试学校",
        "course_name": "参考答案原型",
        "objective_sections": [
            {"kind": "single", "score_per_question": 2, "option_labels": ["A", "B", "C", "D"],
             "question_ids": ["q-objective-1"]},
        ],
        "subjective_questions": [
            {"id": "q-fill-1", "kind": "fill", "score": 3},
            {"id": "q-calc-1", "kind": "calculation", "score": 5},
        ],
    }


def payload():
    return {
        "project": project(),
        "answers": {
            "q-objective-1": {"choices": ["B"], "teacher_confirmed": True},
            "q-fill-1": {"accepted_answers": ["42", "四十二"], "teacher_confirmed": True},
            "q-calc-1": {
                "text": "由公式计算得到 12N",
                "assets": [{
                    "name": "答案.png", "mime": "image/png",
                    "data": base64.b64encode(PNG_1X1).decode("ascii"),
                    "crop": {"x": 0.1, "y": 0.2, "w": 0.8, "h": 0.7},
                }],
                "rubric": [
                    {"score": 2, "description": "列出公式"},
                    {"score": 3, "description": "计算正确"},
                ],
                "teacher_confirmed": True,
            },
        },
    }


def test_question_mapping_uses_stable_ids_and_major_numbers():
    items = project_questions(project())
    assert [item["question_id"] for item in items] == ["q-objective-1", "q-fill-1", "q-calc-1"]
    assert [item["display_number"] for item in items] == ["一1", "二1", "三1"]
    assert items[0]["options"] == ["A", "B", "C", "D"]


def test_bundle_is_versioned_deterministic_and_self_validating():
    first, manifest = build_bundle(payload())
    second, _ = build_bundle(payload())
    assert first == second
    assert manifest["format"] == BUNDLE_FORMAT
    assert manifest["schema_version"] == BUNDLE_SCHEMA_VERSION
    assert manifest["producer"]["version"] == WORKBENCH_VERSION
    assert manifest["validation"] == {"complete": True, "warning_count": 0, "warnings": []}
    checked = validate_bundle(first)
    assert checked["paper"]["revision"] == 7
    calc = next(item for item in checked["questions"] if item["question_id"] == "q-calc-1")
    assert calc["answer"]["assets"][0]["crop"] == {"x": .1, "y": .2, "w": .8, "h": .7}
    with zipfile.ZipFile(io.BytesIO(first)) as archive:
        assert set(archive.namelist()) == {"manifest.json", "paper.jypaper", "answers/q-calc-1/01.png"}
        assert archive.read("answers/q-calc-1/01.png") == PNG_1X1


def test_incomplete_answers_export_with_explicit_warnings():
    data = payload()
    del data["answers"]["q-fill-1"]
    package, manifest = build_bundle(data)
    assert package
    assert manifest["validation"]["complete"] is False
    assert any("二1尚未录入" in warning for warning in manifest["validation"]["warnings"])


def test_rubric_mismatch_is_warning_not_silent():
    data = payload()
    data["answers"]["q-calc-1"]["rubric"][1]["score"] = 1
    _, manifest = build_bundle(data)
    assert any("评分点合计 3 分" in warning for warning in manifest["validation"]["warnings"])


@pytest.mark.parametrize("crop", [
    {"x": -0.1, "y": 0, "w": 1, "h": 1},
    {"x": 0.5, "y": 0, "w": 0.6, "h": 1},
    {"x": 0, "y": 0, "w": 0, "h": 1},
])
def test_invalid_crop_is_rejected(crop):
    data = payload()
    data["answers"]["q-calc-1"]["assets"][0]["crop"] = crop
    with pytest.raises(BundleError, match="裁剪区域"):
        build_bundle(data)


def test_unknown_question_and_invalid_option_are_rejected():
    data = payload()
    data["answers"]["unknown"] = {"text": "bad"}
    with pytest.raises(BundleError, match="不存在"):
        build_bundle(data)
    data = payload()
    data["answers"]["q-objective-1"]["choices"] = ["Z"]
    with pytest.raises(BundleError, match="无效选项"):
        build_bundle(data)


def test_validator_detects_modified_asset():
    package, _ = build_bundle(payload())
    source = zipfile.ZipFile(io.BytesIO(package))
    output = io.BytesIO()
    with source, zipfile.ZipFile(output, "w") as target:
        for info in source.infolist():
            raw = source.read(info.filename)
            if info.filename.endswith(".png"):
                raw += b"tampered"
            target.writestr(info, raw)
    with pytest.raises(BundleError, match="校验失败"):
        validate_bundle(output.getvalue())

def test_standalone_server_exposes_version_and_package_without_papercraft_routes():
    import threading
    import urllib.error
    import urllib.request

    from reference_workbench.server import create_server

    server = create_server(port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}"
    try:
        with urllib.request.urlopen(origin + "/api/version", timeout=5) as response:
            version = json.load(response)
        assert version == {"version": WORKBENCH_VERSION, "isolated": True}
        request = urllib.request.Request(origin + "/api/package", data=json.dumps(payload()).encode("utf-8"),
                                         headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=5) as response:
            package = response.read()
            assert response.headers["Content-Type"] == "application/vnd.easygrade.reference+zip"
        assert validate_bundle(package)["format"] == BUNDLE_FORMAT
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(origin + "/api/render", timeout=5)
        assert error.value.code == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

def test_unconfirmed_answers_have_visible_export_warnings():
    data = payload()
    data["answers"]["q-calc-1"]["teacher_confirmed"] = False
    _, manifest = build_bundle(data)
    assert any("尚未由教师核对" in w for w in manifest["validation"]["warnings"])


@pytest.mark.parametrize("choices", [["A", "B"], ["B", "B"]])
def test_single_choice_must_not_have_multiple_or_duplicate_answers(choices):
    data = payload()
    data["answers"]["q-objective-1"]["choices"] = choices
    with pytest.raises(BundleError, match="数量无效"):
        build_bundle(data)
