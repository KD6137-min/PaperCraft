"""新增题目对话框：教师先选题型，再输入分值/高度。"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel,
    QVBoxLayout,
)

from app.model.question import (
    OBJECTIVE_KIND_LABELS, SUBJECTIVE_KIND_LABELS, SUBJECTIVE_KINDS,
    DEFAULT_OBJECTIVE_SCORE, DEFAULT_SUBJECTIVE_HEIGHT, DEFAULT_SUBJECTIVE_SCORE,
)

TYPE_ITEMS: list[tuple[str, str, str]] = (
    [("single", "选择题（客观题）", "objective"),
     ("multi", "多选题（客观题）", "objective"),
     ("judge", "判断题（客观题）", "objective")]
    + [(k, f"{SUBJECTIVE_KIND_LABELS[k]}（主观题）", "subjective") for k in SUBJECTIVE_KINDS]
)


class AddQuestionDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("新增题目")
        self.setMinimumWidth(360)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.type_combo = QComboBox()
        for kind, label, category in TYPE_ITEMS:
            self.type_combo.addItem(label, (kind, category))
        self.score_spin = QDoubleSpinBox()
        self.score_spin.setRange(0, 100)
        self.score_spin.setDecimals(1)
        self.score_spin.setSuffix(" 分")
        self.height_spin = QDoubleSpinBox()
        self.height_spin.setRange(10, 300)
        self.height_spin.setDecimals(1)
        self.height_spin.setSuffix(" mm")
        form.addRow("题型", self.type_combo)
        form.addRow("分值", self.score_spin)
        form.addRow("整块高度", self.height_spin)
        layout.addLayout(form)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color:#666; font-size:11px;")
        layout.addWidget(self.note)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("新增")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.type_combo.currentIndexChanged.connect(self._sync)
        self._sync()

    def _current(self) -> tuple[str, str]:
        return self.type_combo.currentData()

    def _sync(self) -> None:
        kind, category = self._current()
        if category == "objective":
            self.score_spin.setValue(DEFAULT_OBJECTIVE_SCORE.get(kind, 2.0))
            self.score_spin.setEnabled(False)
            self.height_spin.setEnabled(False)
            self.note.setText("客观题每题分值沿用当前题型设置；加入后可在左侧题量/分值处统一调整。")
        else:
            self.score_spin.setEnabled(True)
            self.height_spin.setEnabled(True)
            self.score_spin.setValue(DEFAULT_SUBJECTIVE_SCORE.get(kind, 10.0))
            self.height_spin.setValue(DEFAULT_SUBJECTIVE_HEIGHT.get(kind, 45.0))
            self.note.setText("主观题会出现在“主观题”列表中，可在预览中调整高度或题干图片。")

    @property
    def kind(self) -> str:
        return self._current()[0]

    @property
    def category(self) -> str:
        return self._current()[1]

    @property
    def score(self) -> float:
        return float(self.score_spin.value())

    @property
    def height_mm(self) -> float:
        return float(self.height_spin.value())
