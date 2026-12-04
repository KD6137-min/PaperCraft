"""Web edition ordering: every consecutive run of a kind is a major section."""
from dataclasses import fields
from copy import deepcopy

from app.model.project import Project
from web.spec import web_paper_spec


DEFAULT_SCHOOL_NAME = "中国民用航空飞行学院答题卡"
STUDENT_ID_DIGITS = 11


class WebProject(Project):
    def __post_init__(self):
        super().__post_init__()
        self.student_digits = STUDENT_ID_DIGITS

    @staticmethod
    def default() -> "WebProject":
        project = Project.default()
        project.school_name = DEFAULT_SCHOOL_NAME
        project.course_name = ""
        for question in project.subjective_questions:
            if question.kind == "calculation":
                question.kind = "short"
        project.refresh_revision()
        data = project.to_dict()
        data["web_tiling"] = {"version": 1}
        return WebProject.from_dict(data)

    @staticmethod
    def from_dict(data):
        # Legacy files may contain a configurable digit count. Normalize before
        # parsing so imports, preview, PDF and the offline editor all use 11.
        data = {**data, "student_id": {**(data.get("student_id") or {}), "digits": STUDENT_ID_DIGITS}}
        base = Project.from_dict(data)
        if "school_name" not in data:
            base.school_name = DEFAULT_SCHOOL_NAME
        base.paper_spec = web_paper_spec(base.paper_spec)
        base.layout_options.rows_per_line = 20
        base.seal_line = True
        base.show_score_table = True
        project = WebProject(**{field.name: getattr(base, field.name) for field in fields(Project)})
        project.continuation_settings = {
            item["id"]: dict(item["web_continuation"])
            for item in data.get("subjective_questions", [])
            if isinstance(item, dict) and isinstance(item.get("web_continuation"), dict)
            and item.get("id") in {q.id for q in project.subjective_questions}
        }
        project.fixed_height_ids = {
            item["id"] for item in data.get("subjective_questions", [])
            if isinstance(item, dict) and item.get("web_fixed_height") is True
            and item.get("id") in {q.id for q in project.subjective_questions}
        }
        project.primary_end_ids = {
            item["id"] for item in data.get("subjective_questions", [])
            if isinstance(item, dict) and item.get("web_end_at_primary") is True
            and item.get("id") in {q.id for q in project.subjective_questions}
        }
        project.placement_base_heights = {
            item["id"]: item["web_placement_base_height_mm"]
            for item in data.get("subjective_questions", [])
            if isinstance(item, dict) and "web_placement_base_height_mm" in item
            and item.get("id") in {q.id for q in project.subjective_questions}
        }
        from web.fill import validate_blanks
        for question in project.subjective_questions:
            validate_blanks(question)
        project.web_tiling = deepcopy(data.get("web_tiling"))
        return project

    def to_dict(self):
        data = super().to_dict()
        if getattr(self, "web_tiling", None) is not None:
            data["web_tiling"] = deepcopy(self.web_tiling)
        settings = getattr(self, "continuation_settings", {})
        for item in data["subjective_questions"]:
            if item["id"] in settings:
                item["web_continuation"] = dict(settings[item["id"]])
            if item["id"] in getattr(self, "fixed_height_ids", set()):
                item["web_fixed_height"] = True
            if item["id"] in getattr(self, "primary_end_ids", set()):
                item["web_end_at_primary"] = True
            if item["id"] in getattr(self, "placement_base_heights", {}):
                item["web_placement_base_height_mm"] = self.placement_base_heights[item["id"]]
        return data

    def clone(self):
        return self.from_dict(self.to_dict())

    def subjective_groups(self):
        groups = []
        for question in self.subjective_questions:
            if not groups or groups[-1][0] != question.kind:
                groups.append((question.kind, []))
            groups[-1][1].append(question)
        return groups

    def display_number(self, qid):
        item = self.major_index_map().get(qid)
        return f"{item[0].major_label}.{item[1]}" if item else "?"
