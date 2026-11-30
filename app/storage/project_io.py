"""`.jypaper` 项目文件读写：UTF-8 JSON，临时文件 + 原子替换。"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from app.model.project import Project


class ProjectFormatError(ValueError):
    """项目文件损坏或版本不受支持。"""


def _migrate(data: dict[str, Any]) -> dict[str, Any]:
    schema = data.get("schema_version")
    if schema is None:
        # 早期草案文件：补默认 schema，其余字段由 Project.from_dict 容错
        data = dict(data)
        data["schema_version"] = "1.0"
        schema = "1.0"
    if schema not in ("1.0",):
        raise ProjectFormatError(f"不支持的项目文件版本：{schema}")
    # 1.0 为当前版本，无需结构迁移；保留入口以便后续版本升级
    return data


def load_project(path: str | os.PathLike[str]) -> Project:
    path = Path(path)
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProjectFormatError(f"无法读取项目文件：{exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ProjectFormatError(f"项目文件不是有效的 JSON：{exc}") from exc
    if not isinstance(data, dict):
        raise ProjectFormatError("项目文件根节点必须是对象。")
    try:
        return Project.from_dict(_migrate(data))
    except (KeyError, TypeError, ValueError) as exc:
        raise ProjectFormatError(f"项目文件内容不完整或类型错误：{exc}") from exc


def save_project(project: Project, path: str | os.PathLike[str]) -> Path:
    path = Path(path)
    if path.suffix.lower() != ".jypaper":
        path = path.with_suffix(".jypaper")
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(project.to_dict(), ensure_ascii=False, indent=2) + "\n"
    fd, name = tempfile.mkstemp(prefix=f".{path.stem}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(name, path)
    except Exception:
        try:
            os.unlink(name)
        except OSError:
            pass
        raise
    return path
