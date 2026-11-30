"""题型定义、默认值与题库条目。"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable

OBJECTIVE_KINDS: tuple[str, ...] = ("single", "multi", "judge")
SUBJECTIVE_KINDS: tuple[str, ...] = ("fill", "short", "calculation", "drawing", "other")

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
    "other": "其他",
}

SUBJECTIVE_TYPE_NAMES = {
    "fill": "fill_blank",
    "short": "short_answer",
    "calculation": "calculation",
    "drawing": "drawing",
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
    "other": 10.0,
}

# 主观题默认整块高度（含题号/提示带）与最小净作答高度
DEFAULT_SUBJECTIVE_HEIGHT = {
    "fill": 24.0,
    "short": 45.0,
    "calculation": 58.0,
    "drawing": 58.0,
    "other": 45.0,
}

MIN_SUBJECTIVE_ANSWER = {
    "fill": 12.0,
    "short": 25.0,
    "calculation": 35.0,
    "drawing": 35.0,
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

    @property
    def type_name(self) -> str:
        return SUBJECTIVE_TYPE_NAMES.get(self.kind, "other")

    @property
    def label(self) -> str:
        return SUBJECTIVE_KIND_LABELS.get(self.kind, "其他")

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
            "hint": self.hint,
        }

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "SubjectiveQuestion":
        kind = str(d.get("kind", "other"))
        if kind not in SUBJECTIVE_KINDS:
            kind = "other"
        qid = str(d.get("id") or new_question_id())
        height = float(d.get("height_mm", DEFAULT_SUBJECTIVE_HEIGHT.get(kind, 45.0)))
        return SubjectiveQuestion(
            id=qid,
            kind=kind,
            score=float(d.get("score", 10.0)),
            height_mm=height,
            hint=str(d.get("hint", "")),
        )
