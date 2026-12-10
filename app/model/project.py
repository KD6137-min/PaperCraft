"""可保存项目模型（.jypaper）。"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Iterable

from .question import (
    DEFAULT_OBJECTIVE_SCORE,
    DEFAULT_OPTION_LABELS,
    DEFAULT_SUBJECTIVE_HEIGHT,
    OBJECTIVE_KINDS,
    ObjectiveSection,
    SUBJECTIVE_KINDS,
    SubjectiveQuestion,
    deterministic_question_id,
    new_question_id,
)
from .template_spec import PaperSpec
from app import SCHEMA_VERSION, TEMPLATE_ID

SUPPORTED_SCHEMA_VERSIONS = {"1.0"}

CN_NUMERALS = "一二三四五六七八九十"


def cn_number(n: int) -> str:
    if 1 <= n <= 10:
        return CN_NUMERALS[n - 1]
    if 11 <= n < 20:
        return "十" + CN_NUMERALS[n - 11]
    if n <= 99:
        return CN_NUMERALS[n // 10 - 1] + "十" + (CN_NUMERALS[n % 10 - 1] if n % 10 else "")
    return str(n)


OBJECTIVE_MAJOR_NAMES = {"single": "选择题", "multi": "多选题", "judge": "判断题"}
SUBJECTIVE_MAJOR_NAMES = {
    "fill": "填空题", "short": "简答题", "calculation": "计算题",
    "drawing": "作图题", "essay": "论述题", "comprehensive": "综合题", "english_writing": "英语作文题", "other": "其他",
}


@dataclass
class MajorSection:
    major_index: int
    major_label: str
    kind: str
    category: str                 # objective / subjective
    name: str                     # 选择题 / 填空题 …
    question_ids: list[str]
    score_per_question: float | None
    subtotal: float
    score_mode: str               # section / per_question
    minor_numbers: dict[str, int]

    @property
    def count(self) -> int:
        return len(self.question_ids)

    @property
    def title(self) -> str:
        return f"{self.major_label}、{self.name}"

    def score_header(self) -> str:
        if self.category == "objective" and self.score_per_question is not None:
            return f"每题 {self.score_per_question:g} 分，共 {self.subtotal:g} 分"
        return f"共 {self.subtotal:g} 分"


@dataclass
class LayoutOptions:
    rows_per_line: int = 20
    first_page_subjective_slack: bool = True
    fill_last_block: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "rows_per_line": self.rows_per_line,
            "first_page_subjective_slack": self.first_page_subjective_slack,
            "fill_last_block": self.fill_last_block,
        }

    @staticmethod
    def from_dict(d: dict[str, Any] | None) -> "LayoutOptions":
        opts = LayoutOptions()
        if d:
            opts.rows_per_line = int(d.get("rows_per_line", 20))
            opts.first_page_subjective_slack = bool(d.get("first_page_subjective_slack", True))
            opts.fill_last_block = bool(d.get("fill_last_block", True))
        opts.rows_per_line = max(5, min(20, opts.rows_per_line))
        if opts.rows_per_line % 5:
            opts.rows_per_line -= opts.rows_per_line % 5
            opts.rows_per_line = max(5, opts.rows_per_line)
        return opts


@dataclass
class Project:
    school_name: str = "中国民航飞行学院试卷"
    course_name: str = "未命名课程"
    class_names: str = ""
    exam_duration_min: int = 120
    variant: str = "A"
    target_total_score: float = 100.0
    seal_line: bool = True
    show_score_table: bool = True
    student_digits: int = 11
    student_handwrite_row: bool = True
    objective_sections: list[ObjectiveSection] = None  # type: ignore[assignment]
    subjective_questions: list[SubjectiveQuestion] = None  # type: ignore[assignment]
    paper_spec: PaperSpec = None  # type: ignore[assignment]
    layout_options: LayoutOptions = None  # type: ignore[assignment]
    font_family: str = "Droid Sans Fallback"
    blank_pages: int = 0
    revision: int = 1
    schema_version: str = SCHEMA_VERSION
    template_id: str = TEMPLATE_ID

    def __post_init__(self) -> None:
        if self.objective_sections is None:
            self.objective_sections = []
        if self.subjective_questions is None:
            self.subjective_questions = []
        if self.paper_spec is None:
            self.paper_spec = PaperSpec()
        if self.layout_options is None:
            self.layout_options = LayoutOptions()
        self.normalize()

    # ---------- 构造 ----------
    @staticmethod
    def _new_section(kind: str, count: int, seed: str | None = None) -> ObjectiveSection:
        ids = [deterministic_question_id(f"{seed}-{kind}-{i}") if seed else new_question_id()
               for i in range(count)]
        return ObjectiveSection(
            kind=kind,
            question_ids=ids,
            score_per_question=DEFAULT_OBJECTIVE_SCORE[kind],
            option_labels=list(DEFAULT_OPTION_LABELS[kind]),
        )

    @staticmethod
    def default() -> "Project":
        p = Project(
            course_name="未命名课程",
            class_names="",
            objective_sections=[
                Project._new_section("single", 20),
                Project._new_section("multi", 0),
                Project._new_section("judge", 0),
            ],
            subjective_questions=[
                SubjectiveQuestion(new_question_id(), "fill", 2.0, 14.0),
                SubjectiveQuestion(new_question_id(), "fill", 2.0, 14.0),
                SubjectiveQuestion(new_question_id(), "fill", 2.0, 14.0),
                SubjectiveQuestion(new_question_id(), "fill", 2.0, 14.0),
                SubjectiveQuestion(new_question_id(), "fill", 2.0, 14.0),
                SubjectiveQuestion(new_question_id(), "calculation", 10.0, 50.0),
                SubjectiveQuestion(new_question_id(), "calculation", 15.0, 60.0),
                SubjectiveQuestion(new_question_id(), "calculation", 15.0, 60.0),
                SubjectiveQuestion(new_question_id(), "calculation", 20.0, 75.0),
            ],
        )
        for section in p.objective_sections:
            if section.kind == "single":
                section.score_per_question = 1.5
        p.refresh_revision()
        return p

    @staticmethod
    def capacity_example(count: int = 100, seed: str = "capacity") -> "Project":
        p = Project(
            school_name="中国民航飞行学院试卷",
            course_name="容量验收样卷",
            class_names="电子 2301-2307",
            exam_duration_min=120,
            variant="A",
            target_total_score=float(count),
            objective_sections=[
                Project._new_section("single", count, seed),
                ObjectiveSection("multi", [], 3.0, list(DEFAULT_OPTION_LABELS["multi"])),
                ObjectiveSection("judge", [], 2.0, list(DEFAULT_OPTION_LABELS["judge"])),
            ],
            subjective_questions=[],
        )
        # 每题 1 分：section 分值统一为 1
        for s in p.objective_sections:
            if s.kind == "single":
                s.score_per_question = 1.0
        p.refresh_revision()
        return p

    # ---------- 规格化 ----------
    def normalize(self) -> None:
        self.paper_spec.sanitize()
        by_kind = {s.kind: s for s in self.objective_sections}
        ordered: list[ObjectiveSection] = []
        for kind in OBJECTIVE_KINDS:
            section = by_kind.get(kind)
            if section is None:
                section = ObjectiveSection(
                    kind=kind,
                    question_ids=[],
                    score_per_question=DEFAULT_OBJECTIVE_SCORE[kind],
                    option_labels=list(DEFAULT_OPTION_LABELS[kind]),
                )
            if not section.option_labels:
                section.option_labels = list(DEFAULT_OPTION_LABELS[kind])
            if kind == "judge" and section.option_labels == ["A", "B"]:
                # 恢复为直接填涂 对/错
                section.option_labels = ["对", "错"]
            ordered.append(section)
        self.objective_sections = ordered
        self.student_digits = max(8, min(16, int(self.student_digits)))
        self.blank_pages = max(0, min(10, int(self.blank_pages)))
        self.layout_options.rows_per_line = max(5, min(20, int(self.layout_options.rows_per_line)))
        if self.layout_options.rows_per_line % 5:
            self.layout_options.rows_per_line -= self.layout_options.rows_per_line % 5
        for q in self.subjective_questions:
            if q.kind not in SUBJECTIVE_KINDS:
                q.kind = "other"
            q.height_mm = max(q.min_height_mm, float(q.height_mm))
            q.score = max(0.0, float(q.score))

    # ---------- 派生 ----------
    @property
    def objective_count(self) -> int:
        return sum(s.count for s in self.objective_sections)

    @property
    def subjective_count(self) -> int:
        return len(self.subjective_questions)

    @property
    def total_question_count(self) -> int:
        return self.objective_count + self.subjective_count

    @property
    def total_score(self) -> float:
        return round(sum(s.subtotal for s in self.objective_sections)
                     + sum(q.score for q in self.subjective_questions), 6)

    @property
    def score_matches_target(self) -> bool:
        return abs(self.total_score - self.target_total_score) < 1e-6

    def section(self, kind: str) -> ObjectiveSection:
        for s in self.objective_sections:
            if s.kind == kind:
                return s
        raise KeyError(kind)

    def objective_questions(self) -> list[tuple[int, ObjectiveSection, str]]:
        """按全局题号返回 (number, section, question_id)。"""
        out: list[tuple[int, ObjectiveSection, str]] = []
        number = 1
        for section in self.objective_sections:
            for qid in section.question_ids:
                out.append((number, section, qid))
                number += 1
        return out

    def subjective_groups(self) -> list[tuple[str, list[SubjectiveQuestion]]]:
        """按题型分组，保持题型首次出现顺序；组内保持原列表顺序。"""
        groups: dict[str, list[SubjectiveQuestion]] = {}
        order: list[str] = []
        for q in self.subjective_questions:
            if q.kind not in groups:
                groups[q.kind] = []
                order.append(q.kind)
            groups[q.kind].append(q)
        return [(kind, groups[kind]) for kind in order]

    def numbered_subjective(self) -> list[tuple[int, SubjectiveQuestion]]:
        start = self.objective_count + 1
        flat = [q for _kind, items in self.subjective_groups() for q in items]
        return [(start + i, q) for i, q in enumerate(flat)]

    def major_sections(self) -> list[MajorSection]:
        sections: list[MajorSection] = []
        idx = 0
        for section in self.objective_sections:
            if not section.count:
                continue
            idx += 1
            minors = {qid: i + 1 for i, qid in enumerate(section.question_ids)}
            sections.append(MajorSection(
                major_index=idx, major_label=cn_number(idx), kind=section.kind,
                category="objective", name=OBJECTIVE_MAJOR_NAMES.get(section.kind, section.label),
                question_ids=list(section.question_ids),
                score_per_question=section.score_per_question,
                subtotal=section.subtotal, score_mode="section", minor_numbers=minors,
            ))
        for kind, items in self.subjective_groups():
            if not items:
                continue
            idx += 1
            minors = {q.id: i + 1 for i, q in enumerate(items)}
            sections.append(MajorSection(
                major_index=idx, major_label=cn_number(idx), kind=kind,
                category="subjective", name=SUBJECTIVE_MAJOR_NAMES.get(kind, "其他"),
                question_ids=[q.id for q in items],
                score_per_question=None,
                subtotal=round(sum(q.score for q in items), 6),
                score_mode="section" if kind == "fill" else "per_question",
                minor_numbers=minors,
            ))
        return sections

    def major_index_map(self) -> dict[str, tuple[MajorSection, int]]:
        out: dict[str, tuple[MajorSection, int]] = {}
        for section in self.major_sections():
            for qid in section.question_ids:
                out[qid] = (section, section.minor_numbers[qid])
        return out

    def display_number(self, qid: str) -> str:
        item = self.major_index_map().get(qid)
        if not item:
            return "?"
        section, minor = item
        return f"{section.major_label}{minor}"

    def index_of_subjective(self, qid: str) -> int:
        for i, q in enumerate(self.subjective_questions):
            if q.id == qid:
                return i
        return -1

    def remove_subjective_by_id(self, qid: str) -> SubjectiveQuestion | None:
        index = self.index_of_subjective(qid)
        return self.remove_subjective(index) if index >= 0 else None

    def move_subjective_by_id(self, qid: str, delta: int) -> bool:
        return self.move_subjective(self.index_of_subjective(qid), delta)

    def question_number_map(self) -> dict[str, int]:
        return {qid: n for n, _, qid in self.objective_questions()} | {
            q.id: n for n, q in self.numbered_subjective()
        }

    def section_summaries(self) -> list[tuple[str, str, int, float, float]]:
        """(kind, label, count, per_score, subtotal)，供评分表和题头使用。"""
        rows: list[tuple[str, str, int, float, float]] = []
        for s in self.objective_sections:
            if s.count:
                rows.append((s.kind, s.label, s.count, s.score_per_question, s.subtotal))
        groups: dict[str, list[SubjectiveQuestion]] = {}
        order: list[str] = []
        for q in self.subjective_questions:
            if q.kind not in groups:
                groups[q.kind] = []
                order.append(q.kind)
            groups[q.kind].append(q)
        from .question import SUBJECTIVE_KIND_LABELS
        for kind in order:
            items = groups[kind]
            rows.append((kind, SUBJECTIVE_KIND_LABELS[kind], len(items), 0.0,
                         round(sum(i.score for i in items), 6)))
        return rows

    # ---------- 变更 ----------
    def touch(self) -> None:
        self.revision += 1

    def refresh_revision(self) -> None:
        self.revision = max(1, self.revision)

    def set_objective_count(self, kind: str, count: int) -> None:
        section = self.section(kind)
        count = max(0, int(count))
        while len(section.question_ids) < count:
            section.question_ids.append(new_question_id())
        if len(section.question_ids) > count:
            del section.question_ids[count:]
        self.touch()

    def set_option_labels(self, kind: str, labels: Iterable[str]) -> None:
        from .question import normalize_option_labels
        section = self.section(kind)
        cleaned = normalize_option_labels(labels)
        if cleaned:
            section.option_labels = cleaned
        self.touch()

    def add_subjective(self, kind: str = "short", score: float | None = None,
                       height_mm: float | None = None, hint: str = "") -> SubjectiveQuestion:
        from .question import DEFAULT_SUBJECTIVE_SCORE
        q = SubjectiveQuestion(
            id=new_question_id(),
            kind=kind,
            score=float(score if score is not None
                        else DEFAULT_SUBJECTIVE_SCORE.get(kind, 10.0)),
            height_mm=float(height_mm if height_mm is not None
                            else DEFAULT_SUBJECTIVE_HEIGHT.get(kind, 45.0)),
            hint=hint,
        )
        self.subjective_questions.append(q)
        self.touch()
        return q

    def remove_subjective(self, index: int) -> SubjectiveQuestion | None:
        if 0 <= index < len(self.subjective_questions):
            q = self.subjective_questions.pop(index)
            self.touch()
            return q
        return None

    def move_subjective(self, index: int, delta: int) -> bool:
        target = index + delta
        if 0 <= index < len(self.subjective_questions) and 0 <= target < len(self.subjective_questions):
            items = self.subjective_questions
            items[index], items[target] = items[target], items[index]
            self.touch()
            return True
        return False

    def set_subjective_height(self, question_id: str, height_mm: float) -> bool:
        for q in self.subjective_questions:
            if q.id == question_id:
                q.height_mm = max(q.min_height_mm, float(height_mm))
                self.touch()
                return True
        return False

    def has_manual_slots(self) -> bool:
        return any(q.slot_page is not None for q in self.subjective_questions)

    def clear_manual_slots(self) -> None:
        for q in self.subjective_questions:
            q.slot_page = None
            q.slot_column = None
        self.touch()

    def materialize_slots_from_layout(self, layout) -> bool:
        """把当前可见的页/栏冻结为每个主观题的手动锚点。"""
        changed = False
        for q in self.subjective_questions:
            block = layout.question_layout(q.id)
            if block is not None:
                side = "R" if block.column_id.endswith("-R") else "L"
                if q.slot_page != block.page_index or q.slot_column != side:
                    q.slot_page = block.page_index
                    q.slot_column = side
                    changed = True
            q.start_new_page = False
        if changed:
            self.touch()
        return changed

    # ---------- 序列化 ----------
    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "template_id": self.template_id,
            "school_name": self.school_name,
            "course_name": self.course_name,
            "class_names": self.class_names,
            "exam_duration_min": self.exam_duration_min,
            "variant": self.variant,
            "target_total_score": self.target_total_score,
            "seal_line": self.seal_line,
            "show_score_table": self.show_score_table,
            "student_id": {
                "digits": self.student_digits,
                "handwrite_row": self.student_handwrite_row,
            },
            "objective_sections": [s.to_dict() for s in self.objective_sections],
            "subjective_questions": [q.to_dict() for q in self.subjective_questions],
            "paper_spec": self.paper_spec.to_dict(),
            "layout_options": self.layout_options.to_dict(),
            "font_family": self.font_family,
            "blank_pages": self.blank_pages,
            "revision": self.revision,
        }

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "Project":
        schema = str(d.get("schema_version", "1.0"))
        if schema not in SUPPORTED_SCHEMA_VERSIONS:
            raise ValueError(f"不支持的项目 schema_version：{schema}")
        sid = d.get("student_id") or {}
        p = Project(
            school_name=str(d.get("school_name", "中国民航飞行学院试卷")),
            course_name=str(d.get("course_name", "未命名课程")),
            class_names=str(d.get("class_names", "")),
            exam_duration_min=int(d.get("exam_duration_min", 120)),
            variant=str(d.get("variant", "A")),
            target_total_score=float(d.get("target_total_score", 100.0)),
            seal_line=bool(d.get("seal_line", True)),
            show_score_table=bool(d.get("show_score_table", True)),
            student_digits=int(sid.get("digits", 11)),
            student_handwrite_row=bool(sid.get("handwrite_row", True)),
            objective_sections=[ObjectiveSection.from_dict(s) for s in (d.get("objective_sections") or [])],
            subjective_questions=[SubjectiveQuestion.from_dict(q) for q in (d.get("subjective_questions") or [])],
            paper_spec=PaperSpec.from_dict(d.get("paper_spec")),
            layout_options=LayoutOptions.from_dict(d.get("layout_options")),
            font_family=str(d.get("font_family", "Droid Sans Fallback")),
            blank_pages=max(0, min(10, int(d.get("blank_pages", 0)))),
            revision=int(d.get("revision", 1)),
            schema_version=SCHEMA_VERSION,
            template_id=str(d.get("template_id", TEMPLATE_ID)),
        )
        return p

    def clone(self) -> "Project":
        return Project.from_dict(self.to_dict())

    def copy_dict(self) -> dict[str, Any]:
        return copy.deepcopy(self.to_dict())
