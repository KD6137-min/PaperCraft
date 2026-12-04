"""Local-only crash recovery; never writes teachers' explicitly saved projects."""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import threading
import time

MAX_DRAFT_BYTES = 16 * 1024 * 1024
_ID = re.compile(r"[a-f0-9-]{36}\Z")


def atomic_write(path: Path, data: bytes):
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        with temporary.open("wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class DraftStore:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()

    def path(self, document):
        if not isinstance(document, str) or not _ID.fullmatch(document):
            raise ValueError("草稿标识无效")
        return self.root / (document + ".json")

    def read(self, document):
        path = self.path(document)
        with self.lock:
            for candidate in (path, path.with_suffix(".previous")):
                try:
                    if candidate.stat().st_size > MAX_DRAFT_BYTES:
                        continue
                    record = json.loads(candidate.read_text(encoding="utf-8"))
                    if (record["format"] == 1 and record["id"] == document
                            and isinstance(record["project"], dict)
                            and isinstance(record["sequence"], int)):
                        return record
                except (OSError, ValueError, KeyError, TypeError):
                    continue
        raise ValueError("草稿不存在或已损坏；请打开手动保存的项目")

    def list(self):
        records = []
        with self.lock:
            for path in self.root.glob("*.json"):
                try:
                    record = self.read(path.stem)
                    records.append({k: record[k] for k in ("id", "sequence", "updated", "title")})
                except ValueError:
                    continue
        return sorted(records, key=lambda r: r["updated"], reverse=True)

    def save(self, document, sequence, project):
        path = self.path(document)
        if type(sequence) is not int or sequence < 1 or not isinstance(project, dict):
            raise ValueError("草稿数据无效")
        if not isinstance(project.get("subjective_questions"), list):
            raise ValueError("草稿缺少题目信息")
        record = dict(format=1, id=document, sequence=sequence, updated=int(time.time()*1000),
                      title=str(project.get("course_name") or "未命名答题卡")[:200], project=project)
        data = json.dumps(record, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(data) > MAX_DRAFT_BYTES:
            raise ValueError("草稿超过16MB，请手动保存项目文件")
        with self.lock:
            try:
                previous = self.read(document)
            except ValueError:
                previous = None
            if previous and previous["sequence"] >= sequence:
                return previous["sequence"]
            if previous:
                atomic_write(path.with_suffix(".previous"), json.dumps(previous, ensure_ascii=False).encode("utf-8"))
            atomic_write(path, data)
        return sequence
