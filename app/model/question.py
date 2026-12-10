"""题型定义、默认值与题库条目。"""
from __future__ import annotations

import uuid
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Iterable

OBJECTIVE_KINDS: tuple[str, ...] = ("single", "multi", "judge")
SUBJECTIVE_KINDS: tuple[str, ...] = ("fill", "short", "calculation", "drawing", "essay", "comprehensive", "english_writing", "other")

OBJECTIVE_KIND_LABELS = {
    "single": "单选题",
    "multi": "多选题",
    "judge": "判断题",
}

OBJECTIVE_TYPE_NAMES = {
    "single": "single_choice",
    "multi": "multi_choice",
    "judge": "true_false",
}

SUBJECTIVE_KIND_LABELS = {
    "fill": "填空",
    "short": "简答",
    "calculation": "计算",
    "drawing": "作图",
    "essay": "论述",
    "comprehensive": "综合",
    "english_writing": "英语作文",
    "other": "其他",
}

SUBJECTIVE_TYPE_NAMES = {
    "fill": "fill_blank",
    "short": "short_answer",
    "calculation": "calculation",
    "drawing": "drawing",
    "essay": "essay",
    "comprehensive": "comprehensive",
    "english_writing": "english_writing",
    "other": "other",
}

DEFAULT_OPTION_LABELS: dict[str, list[str]] = {
    "single": ["A", "B", "C", "D"],
    "multi": ["A", "B", "C", "D", "E"],
    "judge": ["对", "错"],
}

DEFAULT_OBJECTIVE_SCORE = {"single": 2.0, "multi": 3.0, "judge": 2.0}

DEFAULT_SUBJECTIVE_SCORE = {
    "fill": 2.0,
    "short": 10.0,
    "calculation": 10.0,
    "drawing": 10.0,
    "essay": 15.0,
    "comprehensive": 20.0,
    "english_writing": 15.0,
    "other": 10.0,
}

# 主观题默认整块高度（含题号/提示带）与最小净作答高度
DEFAULT_SUBJECTIVE_HEIGHT = {
    "fill": 14.0,
    "short": 45.0,
    "calculation": 58.0,
    "drawing": 58.0,
    "essay": 65.0,
    "comprehensive": 65.0,
    "english_writing": 65.0,
    "other": 45.0,
}

MIN_SUBJECTIVE_ANSWER = {
    "fill": 2.0,
    "short": 25.0,
    "calculation": 35.0,
    "drawing": 35.0,
    "essay": 40.0,
    "comprehensive": 40.0,
    "english_writing": 40.0,
    "other": 25.0,
}


def new_question_id() -> str:
    return "q-" + uuid.uuid4().hex[:12]


def deterministic_question_id(seed: str) -> str:
    return "q-" + uuid.uuid5(uuid.NAMESPACE_URL, "jypaper:" + seed).hex[:12]


def normalize_option_labels(labels: Iterable[str]) -> list[str]:
    out: list[str] = []
    for value in labels:
        text = str(value).strip()
        if text and text not in out:
            out.append(text)
    return out


@dataclass
class ObjectiveSection:
    kind: str
    question_ids: list[str] = field(default_factory=list)
    score_per_question: float = 2.0
    option_labels: list[str] = field(default_factory=lambda: ["A", "B", "C", "D"])

    @property
    def count(self) -> int:
        return len(self.question_ids)

    @property
    def label(self) -> str:
        return OBJECTIVE_KIND_LABELS.get(self.kind, self.kind)

    @property
    def type_name(self) -> str:
        return OBJECTIVE_TYPE_NAMES.get(self.kind, self.kind)

    @property
    def option_count(self) -> int:
        return len(self.option_labels)

    @property
    def subtotal(self) -> float:
        return round(self.count * self.score_per_question, 6)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "score_per_question": self.score_per_question,
            "option_labels": list(self.option_labels),
            "question_ids": list(self.question_ids),
        }

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "ObjectiveSection":
        kind = str(d.get("kind", "single"))
        if kind not in OBJECTIVE_KINDS:
            kind = "single"
        labels = normalize_option_labels(d.get("option_labels") or DEFAULT_OPTION_LABELS[kind])
        if not labels:
            labels = list(DEFAULT_OPTION_LABELS[kind])
        ids = [str(v) for v in (d.get("question_ids") or [])]
        return ObjectiveSection(
            kind=kind,
            question_ids=ids,
            score_per_question=float(d.get("score_per_question", DEFAULT_OBJECTIVE_SCORE[kind])),
            option_labels=labels,
        )


@dataclass
class SubjectiveQuestion:
    id: str
    kind: str = "short"
    score: float = 10.0
    height_mm: float = 45.0
    hint: str = ""
    # 题干图片：base64 图像数据 + MIME；位置/尺寸相对题块左上角（mm）
    stem_image_data: str = ""
    stem_image_mime: str = "image/png"
    stem_rect: list[float] | None = None
    # 强制从新页开始（自动布局时使用）
    start_new_page: bool = False
    # 手动布局锚点：指定题目所在页/栏（1 起；L/R）。为空时自动排版。
    slot_page: int | None = None
    slot_column: str | None = None

    # Stable per-blank grading data; web editing geometry, not scan segments.
    fill_blanks: list[dict] | None = None
    fill_height_mm: float | None = None

    @property
    def type_name(self) -> str:
        return SUBJECTIVE_TYPE_NAMES.get(self.kind, "other")

    @property
    def label(self) -> str:
        return SUBJECTIVE_KIND_LABELS.get(self.kind, "其他")

    @property
    def has_stem_image(self) -> bool:
        return bool(self.stem_image_data)

    def stem_rect_or_default(self, block_w: float, block_h: float) -> list[float]:
        if self.stem_rect and len(self.stem_rect) == 4:
            x, y, w, h = (float(v) for v in self.stem_rect)
            w, h = max(0.1, w), max(0.1, h)
            scale = min(1.0, max(0.1, block_w - 4.0) / w,
                        max(0.1, block_h - 4.0) / h)
            w, h = w * scale, h * scale
            x = max(2.0, min(x, max(2.0, block_w - w - 2.0)))
            y = max(2.0, min(y, max(2.0, block_h - h - 2.0)))
            return [x, y, w, h]
        w = max(10.0, min(80.0, block_w - 24.0))
        h = max(10.0, min(block_h - 20.0, w * 0.6))
        return [12.0, 10.0, w, h]

    @property
    def min_height_mm(self) -> float:
        # 题号带 8 mm + 净作答高度 + 底部安全边距 4 mm
        return 8.0 + MIN_SUBJECTIVE_ANSWER.get(self.kind, 25.0) + 4.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "score": self.score,
            "height_mm": self.height_mm,
            **({"fill_blanks": deepcopy(self.fill_blanks), "fill_height_mm": self.fill_height_mm} if self.fill_blanks is not None else {}),
            "hint": self.hint,
            "start_new_page": self.start_new_page,
            "slot_page": self.slot_page,
            "slot_column": self.slot_column,
            "stem_image": {
                "data": self.stem_image_data,
                "mime": self.stem_image_mime,
                "rect": list(self.stem_rect) if self.stem_rect else None,
            } if self.stem_image_data else None,
        }

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "SubjectiveQuestion":
        kind = str(d.get("kind", "other"))
        if kind not in SUBJECTIVE_KINDS:
            kind = "other"
        qid = str(d.get("id") or new_question_id())
        height = float(d.get("height_mm", DEFAULT_SUBJECTIVE_HEIGHT.get(kind, 45.0)))
        stem = d.get("stem_image") or {}
        rect = stem.get("rect") if isinstance(stem, dict) else None
        return SubjectiveQuestion(
            id=qid,
            kind=kind,
            score=float(d.get("score", 10.0)),
            height_mm=height,
            fill_blanks=deepcopy(d.get("fill_blanks")),
            fill_height_mm=d.get("fill_height_mm"),
            hint=str(d.get("hint", "")),
            stem_image_data=str(stem.get("data", "")) if isinstance(stem, dict) else "",
            stem_image_mime=str(stem.get("mime", "image/png")) if isinstance(stem, dict) else "image/png",
            stem_rect=[float(v) for v in rect] if rect and len(rect) == 4 else None,
            start_new_page=bool(d.get("start_new_page", False)),
            slot_page=int(d["slot_page"]) if d.get("slot_page") else None,
            slot_column=str(d["slot_column"]) if d.get("slot_column") in ("L", "R") else None,
        )
