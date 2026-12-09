"""Versioned .jygrade bundle builder and validator.

This module deliberately does not import the PaperCraft runtime.  The prototype
reads the public .jypaper JSON shape and therefore cannot change the production
layout, renderer, or desktop application by importing shared mutable state.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import re
import zipfile
from copy import deepcopy
from pathlib import Path
from typing import Any

from . import BUNDLE_FORMAT, BUNDLE_SCHEMA_VERSION, WORKBENCH_VERSION

MAX_ASSET_BYTES = 12 * 1024 * 1024
MAX_TOTAL_ASSET_BYTES = 48 * 1024 * 1024
ALLOWED_MIME = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
OBJECTIVE_LABELS = {"single": "单选题", "multi": "多选题", "judge": "判断题"}
SUBJECTIVE_LABELS = {
    "fill": "填空题", "short": "简答题", "calculation": "计算题",
    "drawing": "作图题", "essay": "论述题", "english_writing": "英语写作题",
    "other": "其他题",
}
CN_NUMERALS = "零一二三四五六七八九十"
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class BundleError(ValueError):
    pass




def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _major_label(index: int) -> str:
    if index <= 10:
        return CN_NUMERALS[index]
    if index < 20:
        return "十" + (CN_NUMERALS[index - 10] if index > 10 else "")
    tens, ones = divmod(index, 10)
    return CN_NUMERALS[tens] + "十" + (CN_NUMERALS[ones] if ones else "")


def project_questions(project: dict[str, Any]) -> list[dict[str, Any]]:
    """Return stable question records without constructing the production model."""
    if not isinstance(project, dict):
        raise BundleError(".jypaper 根节点必须是对象。")
    if project.get("schema_version", "1.0") != "1.0":
        raise BundleError("原型仅支持 .jypaper schema 1.0。")
    questions: list[dict[str, Any]] = []
    seen: set[str] = set()
    major = 0

    for section in project.get("objective_sections") or []:
        if not isinstance(section, dict):
            raise BundleError("objective_sections 包含无效数据。")
        ids = section.get("question_ids") or []
        if not ids:
            continue
        major += 1
        kind = str(section.get("kind", "single"))
        score = float(section.get("score_per_question", 0))
        options = [str(item) for item in (section.get("option_labels") or [])]
        for minor, raw_id in enumerate(ids, 1):
            qid = str(raw_id)
            _append_question(questions, seen, qid, major, minor, kind, score, options)

    last_kind = None
    minor = 0
    for item in project.get("subjective_questions") or []:
        if not isinstance(item, dict):
            raise BundleError("subjective_questions 包含无效数据。")
        kind = str(item.get("kind", "other"))
        if kind != last_kind:
            major += 1
            minor = 0
            last_kind = kind
        minor += 1
        _append_question(questions, seen, str(item.get("id", "")), major, minor,
                         kind, float(item.get("score", 0)), [])
    if not questions:
        raise BundleError("项目中没有题目。")
    return questions


def _append_question(out: list[dict[str, Any]], seen: set[str], qid: str, major: int,
                     minor: int, kind: str, score: float, options: list[str]) -> None:
    if not _SAFE_ID.fullmatch(qid) or qid in seen:
        raise BundleError(f"题目 ID 无效或重复：{qid or '(空)'}")
    if not math.isfinite(score) or score < 0 or score > 10000:
        raise BundleError(f"题目 {qid} 分值无效。")
    seen.add(qid)
    label = OBJECTIVE_LABELS.get(kind, SUBJECTIVE_LABELS.get(kind, "其他题"))
    out.append({
        "question_id": qid,
        "display_number": f"{_major_label(major)}{minor}",
        "section_label": label,
        "kind": kind,
        "score": score,
        "options": options,
        "objective": kind in OBJECTIVE_LABELS,
    })


def _decode_asset(item: dict[str, Any], qid: str, index: int) -> tuple[dict[str, Any], bytes, str]:
    mime = str(item.get("mime", ""))
    suffix = ALLOWED_MIME.get(mime)
    if suffix is None:
        raise BundleError(f"题目 {qid} 的答案图片格式不受支持。")
    encoded = str(item.get("data", ""))
    if encoded.startswith("data:"):
        encoded = encoded.partition(",")[2]
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, UnicodeError) as exc:
        raise BundleError(f"题目 {qid} 的答案图片损坏。") from exc
    if not raw or len(raw) > MAX_ASSET_BYTES:
        raise BundleError(f"题目 {qid} 的单张答案图片必须在 1 字节到 12 MB 之间。")
    crop = item.get("crop") or {"x": 0, "y": 0, "w": 1, "h": 1}
    if not isinstance(crop, dict):
        raise BundleError(f"题目 {qid} 的裁剪区域无效。")
    values = {key: float(crop.get(key, default)) for key, default in (("x", 0), ("y", 0), ("w", 1), ("h", 1))}
    if (not all(math.isfinite(v) for v in values.values()) or values["x"] < 0 or values["y"] < 0
            or values["w"] <= 0 or values["h"] <= 0 or values["x"] + values["w"] > 1.000001
            or values["y"] + values["h"] > 1.000001):
        raise BundleError(f"题目 {qid} 的裁剪区域超出图片。")
    name = f"answers/{qid}/{index:02d}{suffix}"
    metadata = {
        "path": name,
        "mime": mime,
        "sha256": _sha(raw),
        "bytes": len(raw),
        "crop": {key: round(value, 6) for key, value in values.items()},
        "source_name": str(item.get("name", ""))[:255],
    }
    return metadata, raw, name


def build_bundle(payload: dict[str, Any]) -> tuple[bytes, dict[str, Any]]:
    if not isinstance(payload, dict):
        raise BundleError("导出数据必须是对象。")
    project = deepcopy(payload.get("project"))
    questions = project_questions(project)
    raw_answers = payload.get("answers") or {}
    if not isinstance(raw_answers, dict):
        raise BundleError("answers 必须是对象。")
    question_ids = {item["question_id"] for item in questions}
    unknown = sorted(set(raw_answers) - question_ids)
    if unknown:
        raise BundleError("答案包含项目中不存在的题目：" + "、".join(unknown[:5]))

    files: list[tuple[str, bytes]] = []
    answers: list[dict[str, Any]] = []
    warnings: list[str] = []
    total_assets = 0
    for question in questions:
        qid = question["question_id"]
        source = raw_answers.get(qid) or {}
        if not isinstance(source, dict):
            raise BundleError(f"题目 {qid} 的答案数据必须是对象。")
        choices = [str(value)[:64] for value in (source.get("choices") or [])]
        allowed = set(question["options"])
        if question["objective"] and any(choice not in allowed for choice in choices):
            raise BundleError(f"题目 {question['display_number']} 包含无效选项。")
        if len(choices) != len(set(choices)) or (question["kind"] != "multi" and len(choices) > 1):
            raise BundleError(f"题目 {question['display_number']} 的正确选项数量无效。")
        accepted = [str(value).strip()[:2000] for value in (source.get("accepted_answers") or []) if str(value).strip()]
        text = str(source.get("text", "")).strip()[:20000]
        rubric = []
        rubric_total = 0.0
        for order, point in enumerate(source.get("rubric") or [], 1):
            if not isinstance(point, dict):
                raise BundleError(f"题目 {qid} 的评分点无效。")
            score = float(point.get("score", 0))
            description = str(point.get("description", "")).strip()[:2000]
            if not math.isfinite(score) or score < 0 or not description:
                raise BundleError(f"题目 {qid} 的评分点必须包含非负分值和说明。")
            rubric_total += score
            rubric.append({"order": order, "score": score, "description": description})
        if rubric and abs(rubric_total - question["score"]) > 0.001:
            warnings.append(f"{question['display_number']}评分点合计 {rubric_total:g} 分，与题目 {question['score']:g} 分不一致。")

        assets = []
        for index, asset in enumerate(source.get("assets") or [], 1):
            if not isinstance(asset, dict):
                raise BundleError(f"题目 {qid} 的答案图片无效。")
            metadata, raw, name = _decode_asset(asset, qid, index)
            total_assets += len(raw)
            if total_assets > MAX_TOTAL_ASSET_BYTES:
                raise BundleError("答案图片总大小不能超过 48 MB。")
            assets.append(metadata)
            files.append((name, raw))
        complete = bool(choices if question["objective"] else (accepted or text or assets))
        if not complete:
            warnings.append(f"{question['display_number']}尚未录入参考答案。")
        if not source.get("teacher_confirmed", False):
            warnings.append(f"{question['display_number']}尚未由教师核对。")
        answers.append({
            **question,
            "answer": {
                "choices": choices,
                "accepted_answers": accepted,
                "text": text,
                "assets": assets,
                "rubric": rubric,
                "teacher_confirmed": bool(source.get("teacher_confirmed", False)),
            },
            "complete": complete,
        })

    paper_bytes = json.dumps(project, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    manifest = {
        "format": BUNDLE_FORMAT,
        "schema_version": BUNDLE_SCHEMA_VERSION,
        "producer": {"name": "PaperCraft Reference Workbench", "version": WORKBENCH_VERSION},
        "paper": {
            "schema_version": project.get("schema_version", "1.0"),
            "revision": project.get("revision"),
            "school_name": str(project.get("school_name", "")),
            "course_name": str(project.get("course_name", "")),
            "sha256": _sha(paper_bytes),
            "path": "paper.jypaper",
        },
        "questions": answers,
        "validation": {
            "complete": not any(not item["complete"] for item in answers),
            "warning_count": len(warnings),
            "warnings": warnings,
        },
    }
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        _write_zip(archive, "manifest.json", manifest_bytes)
        _write_zip(archive, "paper.jypaper", paper_bytes)
        for name, data in files:
            _write_zip(archive, name, data)
    return output.getvalue(), manifest


def _write_zip(archive: zipfile.ZipFile, name: str, data: bytes) -> None:
    info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    archive.writestr(info, data)


def validate_bundle(source: bytes | str | Path) -> dict[str, Any]:
    data = source if isinstance(source, bytes) else Path(source).read_bytes()
    try:
        archive = zipfile.ZipFile(io.BytesIO(data), "r")
    except zipfile.BadZipFile as exc:
        raise BundleError("文件不是有效的 .jygrade ZIP 包。") from exc
    with archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or any(name.startswith(("/", "\\")) or ".." in Path(name).parts for name in names):
            raise BundleError("答案包包含不安全或重复的路径。")
        try:
            manifest = json.loads(archive.read("manifest.json"))
            paper = archive.read("paper.jypaper")
        except (KeyError, json.JSONDecodeError) as exc:
            raise BundleError("答案包缺少或损坏 manifest.json/paper.jypaper。") from exc
        if manifest.get("format") != BUNDLE_FORMAT or manifest.get("schema_version") != BUNDLE_SCHEMA_VERSION:
            raise BundleError("答案包格式或版本不受支持。")
        if _sha(paper) != manifest.get("paper", {}).get("sha256"):
            raise BundleError("paper.jypaper 哈希不匹配。")
        items = manifest.get("questions")
        if not isinstance(items, list):
            raise BundleError("manifest.questions 必须是数组。")
        seen: set[str] = set()
        for item in items:
            if not isinstance(item, dict):
                raise BundleError("manifest 包含无效题目记录。")
            qid = item.get("question_id")
            if not isinstance(qid, str) or qid in seen:
                raise BundleError("manifest 包含无效或重复题目 ID。")
            seen.add(qid)
            for asset in item.get("answer", {}).get("assets") or []:
                path = asset.get("path")
                if not isinstance(path, str) or path not in names:
                    raise BundleError(f"答案图片缺失：{path}")
                raw = archive.read(path)
                if len(raw) != asset.get("bytes") or _sha(raw) != asset.get("sha256"):
                    raise BundleError(f"答案图片校验失败：{path}")
        try:
            project_items = project_questions(json.loads(paper))
        except (json.JSONDecodeError, UnicodeDecodeError, TypeError, ValueError) as exc:
            raise BundleError("paper.jypaper 内容损坏。") from exc
        if [item["question_id"] for item in project_items] != [item["question_id"] for item in items]:
            raise BundleError("manifest 题目与 paper.jypaper 不一致。")
        return manifest

