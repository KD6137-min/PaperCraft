"""左侧教师属性面板：基本信息、学号、客观题、主观题与高级设置。"""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QPushButton, QScrollArea, QSpinBox, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from .widgets import NoWheelComboBox, NoWheelDoubleSpinBox, NoWheelSpinBox
from app.model.project import Project
from app.model.question import (
    OBJECTIVE_KIND_LABELS, SUBJECTIVE_KIND_LABELS, SUBJECTIVE_KINDS,
)

SUBJECTIVE_LABEL_TO_KIND = {v: k for k, v in SUBJECTIVE_KIND_LABELS.items()}


class PropertyPanel(QScrollArea):
    edit = Signal(str, object)
    selectSubjective = Signal(str)

    def __init__(self, project: Project, parent=None):
        super().__init__(parent)
        self.project = project
        self._loading = False
        self._selected_qid: str | None = None
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setMinimumWidth(320)
        self.setMaximumWidth(400)
        body = QWidget()
        self._body_layout = QVBoxLayout(body)
        self._body_layout.setContentsMargins(10, 10, 10, 10)
        self._body_layout.setSpacing(10)
        self.setWidget(body)
        self._build_quick_actions()
        self._build_basic()
        self._build_student()
        self._build_objective()
        self._build_subjective()
        self._build_pagination()
        self._build_advanced()
        self._body_layout.addStretch(1)
        self.refresh(project)

    # ---------- 构建 ----------
    def _group(self, title: str) -> tuple[QGroupBox, QVBoxLayout]:
        box = QGroupBox(title)
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 14, 10, 10)
        layout.setSpacing(6)
        self._body_layout.addWidget(box)
        return box, layout

    def _build_quick_actions(self) -> None:
        box, layout = self._group("题目快捷操作")
        upload = QPushButton("上传题干图片")
        upload.clicked.connect(lambda: self._emit("stem_upload", self._current_qid()))
        next_page = QPushButton("所选题移到下一页")
        next_page.clicked.connect(
            lambda: self._emit("sub_new_page", (self._current_qid(), True)))
        add_page = QPushButton("新增一页（末尾空白页）")
        add_page.clicked.connect(
            lambda: self._emit("blank_pages", self.project.blank_pages + 1))
        for b in (upload, next_page, add_page):
            layout.addWidget(b)
        tip = QLabel("先在“主观题”列表选中一道题；题干图片上传后可在右侧预览中拖动。")
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#666; font-size:11px;")
        layout.addWidget(tip)

    def _build_basic(self) -> None:
        box, layout = self._group("试卷基本信息")
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(6)
        self.school_edit = QLineEdit()
        self.course_edit = QLineEdit()
        self.class_edit = QLineEdit()
        self.duration_spin = NoWheelSpinBox()
        self.duration_spin.setRange(10, 600)
        self.duration_spin.setSuffix(" 分钟")
        self.variant_combo = NoWheelComboBox()
        self.variant_combo.addItems(["A", "B"])
        self.target_spin = NoWheelDoubleSpinBox()
        self.target_spin.setRange(0, 1000)
        self.target_spin.setDecimals(1)
        self.target_spin.setSuffix(" 分")
        self.seal_check = QCheckBox("显示密封线")
        self.score_check = QCheckBox("显示评分表")
        form.addRow("学校名称", self.school_edit)
        form.addRow("课程名称", self.course_edit)
        form.addRow("适用班级", self.class_edit)
        form.addRow("考试时长", self.duration_spin)
        form.addRow("卷型", self.variant_combo)
        form.addRow("目标总分", self.target_spin)
        form.addRow("", self.seal_check)
        form.addRow("", self.score_check)
        layout.addLayout(form)
        self.score_hint = QLabel("")
        self.score_hint.setStyleSheet("color:#b35c00; font-size:12px;")
        self.score_hint.setWordWrap(True)
        layout.addWidget(self.score_hint)

        self.school_edit.editingFinished.connect(
            lambda: self._emit("basic", ("school_name", self.school_edit.text())))
        self.course_edit.editingFinished.connect(
            lambda: self._emit("basic", ("course_name", self.course_edit.text())))
        self.class_edit.editingFinished.connect(
            lambda: self._emit("basic", ("class_names", self.class_edit.text())))
        self.duration_spin.valueChanged.connect(
            lambda v: self._emit("basic", ("exam_duration_min", int(v))))
        self.variant_combo.currentTextChanged.connect(
            lambda v: self._emit("basic", ("variant", v)))
        self.target_spin.valueChanged.connect(
            lambda v: self._emit("basic", ("target_total_score", float(v))))
        self.seal_check.toggled.connect(
            lambda v: self._emit("basic", ("seal_line", bool(v))))
        self.score_check.toggled.connect(
            lambda v: self._emit("basic", ("show_score_table", bool(v))))

    def _build_student(self) -> None:
        box, layout = self._group("学号填涂区")
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.digits_spin = NoWheelSpinBox()
        self.digits_spin.setRange(8, 16)
        self.handwrite_check = QCheckBox("顶部包含手写数字方格")
        form.addRow("学号位数", self.digits_spin)
        layout.addLayout(form)
        layout.addWidget(self.handwrite_check)
        note = QLabel("一位一列，0–9 自上而下；项目文件不保存学生实际学号。")
        note.setWordWrap(True)
        note.setStyleSheet("color:#666; font-size:11px;")
        layout.addWidget(note)
        self.digits_spin.valueChanged.connect(
            lambda v: self._emit("student_digits", int(v)))
        self.handwrite_check.toggled.connect(
            lambda v: self._emit("handwrite", bool(v)))

    def _build_objective(self) -> None:
        box, layout = self._group("客观题设置")
        self.obj_widgets: dict[str, tuple[QSpinBox, QDoubleSpinBox, QLineEdit]] = {}
        for kind, label in OBJECTIVE_KIND_LABELS.items():
            row = QHBoxLayout()
            row.setSpacing(6)
            name = QLabel(label)
            name.setFixedWidth(52)
            count = NoWheelSpinBox()
            count.setRange(0, 500)
            count.setSuffix(" 题")
            score = NoWheelDoubleSpinBox()
            score.setRange(0, 100)
            score.setDecimals(1)
            score.setSuffix(" 分/题")
            options = QLineEdit()
            options.setPlaceholderText("选项，如 A,B,C,D")
            row.addWidget(name)
            row.addWidget(count, 1)
            row.addWidget(score, 1)
            layout.addLayout(row)
            layout.addWidget(options)
            self.obj_widgets[kind] = (count, score, options)
            count.valueChanged.connect(
                lambda v, k=kind: self._emit("obj_count", (k, int(v))))
            score.valueChanged.connect(
                lambda v, k=kind: self._emit("obj_score", (k, float(v))))
            options.editingFinished.connect(
                lambda k=kind: self._emit_options(k))
        self.obj_summary = QLabel("")
        self.obj_summary.setStyleSheet("color:#555; font-size:11px;")
        self.obj_summary.setWordWrap(True)
        layout.addWidget(self.obj_summary)

    def _build_subjective(self) -> None:
        box, layout = self._group("主观题")
        self.add_kind_combo = NoWheelComboBox()
        for kind in SUBJECTIVE_KINDS:
            self.add_kind_combo.addItem(SUBJECTIVE_KIND_LABELS[kind], kind)
        add_btn = QPushButton("新增")
        add_btn.clicked.connect(
            lambda: self._emit("sub_add", self.add_kind_combo.currentData()))
        batch_spin = NoWheelSpinBox()
        batch_spin.setRange(1, 30)
        batch_spin.setValue(1)
        batch_btn = QPushButton("批量新增")
        batch_btn.clicked.connect(
            lambda: self._emit("sub_add_batch",
                               (self.add_kind_combo.currentData(), batch_spin.value())))
        row = QHBoxLayout()
        row.addWidget(self.add_kind_combo, 1)
        row.addWidget(add_btn)
        row.addWidget(batch_spin)
        row.addWidget(batch_btn)
        layout.addLayout(row)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["题号", "题型", "分值", "高度mm", "新页", "提示"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setMinimumHeight(250)
        page_hint = QLabel("分页：勾选题目行“新页”= 该题从下一页左栏开始；也可用下方“所选题移到下一页”。")
        page_hint.setWordWrap(True)
        page_hint.setStyleSheet("color:#555; font-size:11px;")
        layout.addWidget(page_hint)
        header = self.table.horizontalHeader()
        for col in range(5):
            header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.Stretch)
        layout.addWidget(self.table)
        self.table.itemChanged.connect(self._on_table_item_changed)
        self.table.itemSelectionChanged.connect(self._on_table_selection)

        btns = QHBoxLayout()
        del_btn = QPushButton("删除")
        up_btn = QPushButton("上移")
        down_btn = QPushButton("下移")
        del_btn.clicked.connect(lambda: self._emit("sub_remove", self._current_qid()))
        up_btn.clicked.connect(
            lambda: self._emit("sub_move", (self._current_qid(), -1)))
        down_btn.clicked.connect(
            lambda: self._emit("sub_move", (self._current_qid(), 1)))
        for b in (del_btn, up_btn, down_btn):
            btns.addWidget(b)
        layout.addLayout(btns)

        page_row = QHBoxLayout()
        next_btn = QPushButton("所选题移到下一页")
        next_btn.clicked.connect(
            lambda: self._emit("sub_new_page", (self._current_qid(), True)))
        clear_btn = QPushButton("取消新页")
        clear_btn.clicked.connect(
            lambda: self._emit("sub_new_page", (self._current_qid(), False)))
        page_row.addWidget(next_btn)
        page_row.addWidget(clear_btn)
        layout.addLayout(page_row)

        stem_row = QHBoxLayout()
        self.stem_btn = QPushButton("上传题干图片")
        self.stem_btn.clicked.connect(
            lambda: self._emit("stem_upload", self._current_qid()))
        self.stem_clear_btn = QPushButton("清除图片")
        self.stem_clear_btn.clicked.connect(
            lambda: self._emit("stem_clear", self._current_qid()))
        stem_row.addWidget(self.stem_btn)
        stem_row.addWidget(self.stem_clear_btn)
        layout.addLayout(stem_row)
        self.stem_status = QLabel("未选择题目")
        self.stem_status.setWordWrap(True)
        self.stem_status.setStyleSheet("color:#666; font-size:11px;")
        layout.addWidget(self.stem_status)
        width_row = QHBoxLayout()
        self.stem_width_spin = NoWheelDoubleSpinBox()
        self.stem_width_spin.setRange(8, 160)
        self.stem_width_spin.setDecimals(1)
        self.stem_width_spin.setSuffix(" mm")
        apply_btn = QPushButton("应用图片宽度")
        apply_btn.clicked.connect(
            lambda: self._emit("stem_width", (self._current_qid(),
                                              float(self.stem_width_spin.value()))))
        width_row.addWidget(self.stem_width_spin)
        width_row.addWidget(apply_btn)
        layout.addLayout(width_row)

        tip = QLabel("高度为整个题块高度（含题号带）。勾选“新页”或点“移到下一页”，"
                     "该题将从下一页左栏开始；题干图片上传后可在右侧预览中拖动位置。")
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#666; font-size:11px;")
        layout.addWidget(tip)

    def _build_pagination(self) -> None:
        box, layout = self._group("分页与空白页")
        row = QHBoxLayout()
        row.addWidget(QLabel("末尾空白答题页"))
        self.blank_pages_spin = NoWheelSpinBox()
        self.blank_pages_spin.setRange(0, 10)
        self.blank_pages_spin.setSuffix(" 页")
        row.addWidget(self.blank_pages_spin)
        add_page = QPushButton("+ 新增一页")
        add_page.clicked.connect(
            lambda: self._emit("blank_pages", self.blank_pages_spin.value() + 1))
        del_page = QPushButton("删除末页")
        del_page.clicked.connect(
            lambda: self._emit("blank_pages", max(0, self.blank_pages_spin.value() - 1)))
        row.addWidget(add_page)
        row.addWidget(del_page)
        row.addStretch(1)
        layout.addLayout(row)
        note = QLabel("每道题可在“主观题”表格勾选“新页”移到下一页；"
                      "末尾空白页用于增加没有题目的答题页（仍带页框与定位标记）。")
        note.setWordWrap(True)
        note.setStyleSheet("color:#666; font-size:11px;")
        layout.addWidget(note)
        self.blank_pages_spin.valueChanged.connect(
            lambda v: self._emit("blank_pages", int(v)))

    def _build_advanced(self) -> None:
        box, layout = self._group("高级设置")
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.width_spin = NoWheelDoubleSpinBox()
        self.width_spin.setRange(150, 1200)
        self.width_spin.setDecimals(1)
        self.width_spin.setSuffix(" mm")
        self.height_spin = NoWheelDoubleSpinBox()
        self.height_spin.setRange(100, 1200)
        self.height_spin.setDecimals(1)
        self.height_spin.setSuffix(" mm")
        self.seal_width_spin = NoWheelDoubleSpinBox()
        self.seal_width_spin.setRange(0, 120)
        self.seal_width_spin.setDecimals(1)
        self.seal_width_spin.setSuffix(" mm")
        self.rows_combo = NoWheelComboBox()
        for value in (20, 15, 10):
            self.rows_combo.addItem(f"{value} 题/排", value)
        self.slack_check = QCheckBox("首页左栏余量接排主观题")
        self.debug_check = QCheckBox("显示机器定位调试层（仅预览）")
        form.addRow("纸张宽度", self.width_spin)
        form.addRow("纸张高度", self.height_spin)
        form.addRow("密封区宽度", self.seal_width_spin)
        form.addRow("客观题排版", self.rows_combo)
        layout.addLayout(form)
        layout.addWidget(self.slack_check)
        layout.addWidget(self.debug_check)
        row = QHBoxLayout()
        auto_btn = QPushButton("自动适配每排题数")
        cal_btn = QPushButton("打印校准测试页")
        row.addWidget(auto_btn)
        row.addWidget(cal_btn)
        layout.addLayout(row)
        note = QLabel("默认 364×257 mm，黑白打印务必选择 100% 原始尺寸，"
                      "不得使用“适合纸张”缩放。")
        note.setWordWrap(True)
        note.setStyleSheet("color:#666; font-size:11px;")
        layout.addWidget(note)

        self.width_spin.editingFinished.connect(
            lambda: self._emit("paper", ("width_mm", float(self.width_spin.value()))))
        self.height_spin.editingFinished.connect(
            lambda: self._emit("paper", ("height_mm", float(self.height_spin.value()))))
        self.seal_width_spin.editingFinished.connect(
            lambda: self._emit("paper", ("seal_width_mm", float(self.seal_width_spin.value()))))
        self.rows_combo.currentIndexChanged.connect(
            lambda _i: self._emit("rows", int(self.rows_combo.currentData())))
        self.slack_check.toggled.connect(lambda v: self._emit("slack", bool(v)))
        self.debug_check.toggled.connect(lambda v: self._emit("debug", bool(v)))
        auto_btn.clicked.connect(lambda: self._emit("auto_rows", None))
        cal_btn.clicked.connect(lambda: self._emit("calibration", None))

    # ---------- 事件 ----------
    def _emit(self, op: str, value) -> None:
        if not self._loading:
            self.edit.emit(op, value)

    def _emit_options(self, kind: str) -> None:
        if self._loading:
            return
        edit = self.obj_widgets[kind][2]
        self.edit.emit("obj_options", (kind, edit.text()))

    def _current_row(self) -> int:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        return rows[0].row() if rows else -1

    def _current_qid(self) -> str | None:
        row = self._current_row()
        return self._row_question_id(row) if row >= 0 else None

    def _row_question_id(self, row: int) -> str | None:
        item = self.table.item(row, 0)
        if item is None:
            return None
        return item.data(Qt.UserRole)

    def _on_table_selection(self) -> None:
        if self._loading:
            return
        row = self._current_row()
        if row < 0:
            return
        qid = self._row_question_id(row)
        if qid:
            self._selected_qid = qid
            self._update_stem_status(self.project)
            self.selectSubjective.emit(qid)

    def _on_table_item_changed(self, item: QTableWidgetItem) -> None:
        if self._loading:
            return
        row, col = item.row(), item.column()
        qid = self._row_question_id(row)
        if not qid:
            return
        text = item.text().strip()
        try:
            if col == 2:
                self.edit.emit("sub_field", (qid, "score", float(text)))
            elif col == 3:
                self.edit.emit("sub_field", (qid, "height_mm", float(text)))
            elif col == 4:
                self.edit.emit("sub_field", (qid, "start_new_page",
                                             item.checkState() == Qt.Checked))
            elif col == 5:
                self.edit.emit("sub_field", (qid, "hint", text))
        except ValueError:
            self.edit.emit("refresh_hint", "请输入有效数字。")

    def _on_kind_changed(self, qid: str, label: str) -> None:
        if self._loading:
            return
        kind = SUBJECTIVE_LABEL_TO_KIND.get(label)
        if kind:
            self.edit.emit("sub_field", (qid, "kind", kind))

    def _select_row(self, row: int) -> None:
        self._loading = True
        try:
            self.table.selectRow(row)
        finally:
            self._loading = False

    def select_question(self, qid: str) -> None:
        self._selected_qid = qid
        self._update_stem_status(self.project)
        for row in range(self.table.rowCount()):
            if self._row_question_id(row) == qid:
                if self._current_row() != row:
                    self._select_row(row)
                    self.table.scrollToItem(self.table.item(row, 0))
                return

    # ---------- 刷新 ----------
    def refresh(self, project: Project) -> None:
        self.project = project
        scroll = self.verticalScrollBar().value()
        self._loading = True
        try:
            self.school_edit.setText(project.school_name)
            self.course_edit.setText(project.course_name)
            self.class_edit.setText(project.class_names)
            self.duration_spin.setValue(project.exam_duration_min)
            self.variant_combo.setCurrentText(project.variant)
            self.target_spin.setValue(project.target_total_score)
            self.seal_check.setChecked(project.seal_line)
            self.score_check.setChecked(project.show_score_table)
            self.digits_spin.setValue(project.student_digits)
            self.handwrite_check.setChecked(project.student_handwrite_row)
            for section in project.objective_sections:
                count, score, options = self.obj_widgets[section.kind]
                count.setValue(section.count)
                score.setValue(section.score_per_question)
                options.setText(",".join(section.option_labels))
            self.obj_summary.setText(
                f"客观题共 {project.objective_count} 题，客观题分值合计 "
                f"{sum(s.subtotal for s in project.objective_sections):g} 分")
            if abs(project.total_score - project.target_total_score) < 1e-6:
                self.score_hint.setText(f"总分 {project.total_score:g} 分，与目标一致。")
                self.score_hint.setStyleSheet("color:#2f7d32; font-size:12px;")
            else:
                self.score_hint.setText(
                    f"总分 {project.total_score:g} 分，与目标 {project.target_total_score:g} 分不一致；"
                    "导出前需调整或确认。")
                self.score_hint.setStyleSheet("color:#b35c00; font-size:12px;")
            self._refresh_table(project)
            spec = project.paper_spec
            self.width_spin.setValue(spec.width_mm)
            self.height_spin.setValue(spec.height_mm)
            self.seal_width_spin.setValue(spec.seal_width_mm)
            idx = self.rows_combo.findData(project.layout_options.rows_per_line)
            if idx >= 0:
                self.rows_combo.setCurrentIndex(idx)
            self.slack_check.setChecked(project.layout_options.first_page_subjective_slack)
        finally:
            self._loading = False
        self.verticalScrollBar().setValue(scroll)

    def _refresh_table(self, project: Project) -> None:
        current_qid = self._selected_qid
        if current_qid not in {q.id for q in project.subjective_questions}:
            current_qid = None
            self._selected_qid = None
        rows = project.numbered_subjective()
        self.table.clearContents()
        self.table.setRowCount(len(rows))
        for row, (number, q) in enumerate(rows):
            token = project.display_number(q.id)
            num_item = QTableWidgetItem(token)
            num_item.setData(Qt.UserRole, q.id)
            num_item.setFlags(num_item.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(row, 0, num_item)
            combo = NoWheelComboBox()
            for kind in SUBJECTIVE_KINDS:
                combo.addItem(SUBJECTIVE_KIND_LABELS[kind])
            combo.setCurrentText(q.label)
            self.table.setCellWidget(row, 1, combo)
            combo.currentTextChanged.connect(
                lambda text, qid=q.id: self._on_kind_changed(qid, text))
            for col, value in ((2, f"{q.score:g}"), (3, f"{q.height_mm:g}")):
                self.table.setItem(row, col, QTableWidgetItem(value))
            page_item = QTableWidgetItem()
            page_item.setFlags((page_item.flags() | Qt.ItemIsUserCheckable)
                               & ~Qt.ItemIsEditable)
            page_item.setCheckState(Qt.Checked if q.start_new_page else Qt.Unchecked)
            self.table.setItem(row, 4, page_item)
            hint_item = QTableWidgetItem(q.hint)
            hint_item.setToolTip("可选文字，打印在题号后；题干请用图片上传")
            self.table.setItem(row, 5, hint_item)
        self.table.resizeRowsToContents()
        # 清理 QTableWidget 替换单元格控件时遗留的延迟删除旧控件
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        if current_qid:
            for row in range(self.table.rowCount()):
                if self._row_question_id(row) == current_qid:
                    self._select_row(row)
                    break
        self._update_stem_status(project)

    def _update_stem_status(self, project: Project) -> None:
        qid = self._selected_qid
        q = next((x for x in project.subjective_questions if x.id == qid), None)
        if q is None:
            self.stem_status.setText("未选择题目")
            self.stem_width_spin.setEnabled(False)
            self.stem_btn.setEnabled(False)
            self.stem_clear_btn.setEnabled(False)
            return
        self.stem_btn.setEnabled(True)
        if q.has_stem_image:
            rect = q.stem_rect or []
            size = f"{rect[2]:.0f}×{rect[3]:.0f} mm" if len(rect) == 4 else "默认位置"
            self.stem_status.setText(f"已上传题干图片（{size}），可在预览中拖动位置。")
            self.stem_clear_btn.setEnabled(True)
            self.stem_width_spin.setEnabled(True)
            if len(rect) == 4:
                self.stem_width_spin.blockSignals(True)
                self.stem_width_spin.setValue(rect[2])
                self.stem_width_spin.blockSignals(False)
        else:
            self.stem_status.setText("未上传题干图片。")
            self.stem_clear_btn.setEnabled(False)
            self.stem_width_spin.setEnabled(False)
