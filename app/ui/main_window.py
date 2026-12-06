"""主窗口：工具栏、属性面板、实时预览、撤销、导出与选择联动。"""
from __future__ import annotations

import base64
import math
import os
import re
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QImage, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
    QPushButton, QSizePolicy, QSplitter, QStyle, QTextBrowser, QToolBar, QVBoxLayout, QWidget,
)

from app import APP_NAME, APP_VERSION
from app.export import ExportBlocked, ExportWarningRequired, export_pdf_only
from app.export.calibration import export_calibration_pdf
from app.layout import build_layout
from app.layout.types import LayoutResult, ValidationIssue
from app.model.project import Project
from app.storage import ProjectFormatError, load_project, save_project

from .dialogs import AddQuestionDialog
from .drag_handles import DragSession, StemDragSession
from .history import History
from .paper_view import PaperView
from .property_panel import PropertyPanel
from .question_actions import QuestionActionCard

ORGANIZATION = "JianYue"
APP_KEY = "paper-designer"


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", name).strip(" .")
    return cleaned or "试卷"


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.project = Project.default()
        self.layout: LayoutResult = build_layout(self.project)
        self.current_path: Path | None = None
        self.history = History(self.project.to_dict())
        self.selected_qid: str | None = None
        self.drag_session: DragSession | None = None
        self.stem_session: StemDragSession | None = None
        self.current_page = 1
        self._syncing = False
        self._settings_disabled = bool(os.environ.get("JYPAPER_DISABLE_SETTINGS"))
        self.settings = QSettings(ORGANIZATION, APP_KEY)
        self.setWindowTitle(f"{APP_NAME}[*]")
        self.resize(1440, 900)
        self.setMinimumSize(1100, 720)
        self._build_ui()
        self._build_actions()
        self._build_menus_toolbar()
        self._connect()
        self._restore_settings()
        self._relayout(refresh_panel=True)
        self.view.set_zoom_percent(100)

    # ---------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        self.panel = PropertyPanel(self.project)
        self.view = PaperView()
        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self.panel)
        splitter.addWidget(self.view)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([360, 1080])
        splitter.setChildrenCollapsible(False)
        self.setCentralWidget(splitter)

        bar = self.statusBar()
        self.status_pages = QLabel("共 0 页")
        self.status_score = QLabel("")
        self.status_selected = QLabel("未选择题目")
        self.status_height = QLabel("")
        self.status_error = QLabel("")
        self.status_error.setStyleSheet("color:#c62828;")
        self.status_error.setMaximumWidth(360)
        for label in (self.status_pages, self.status_score, self.status_selected,
                      self.status_height, self.status_error):
            bar.addPermanentWidget(label)
        self.status_pages.setMinimumWidth(70)
        self.status_score.setMinimumWidth(130)
        self.status_selected.setMinimumWidth(130)
        self.status_height.setMinimumWidth(150)

    def _action(self, text: str, slot, shortcut: str | None = None,
                icon: QStyle.StandardPixmap | None = None) -> QAction:
        action = QAction(text, self)
        if icon is not None:
            action.setIcon(self.style().standardIcon(icon))
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(slot)
        return action

    def _build_actions(self) -> None:
        S = QStyle
        self.act_new = self._action("新建", self.new_project, "Ctrl+N", S.SP_FileIcon)
        self.act_open = self._action("打开", self.open_project, "Ctrl+O", S.SP_DialogOpenButton)
        self.act_save = self._action("保存", self.save_project, "Ctrl+S", S.SP_DialogSaveButton)
        self.act_save_as = self._action("另存为", self.save_project_as, "Ctrl+Shift+S")
        self.act_undo = self._action("撤销", self.undo, "Ctrl+Z", S.SP_ArrowBack)
        self.act_redo = self._action("重做", self.redo, "Ctrl+Y", S.SP_ArrowForward)
        self.act_fit = self._action("适合页面", self.view.fit_page, "Ctrl+0")
        self.act_zoom_in = self._action("放大", self.view.zoom_in, "Ctrl+=")
        self.act_zoom_out = self._action("缩小", self.view.zoom_out, "Ctrl+-")
        self.act_prev_page = self._action("上一页", lambda: self._goto_page(self.current_page - 1))
        self.act_next_page = self._action("下一页", lambda: self._goto_page(self.current_page + 1))
        self.act_export_pdf = self._action("导出 PDF", self.export,
                                           "Ctrl+E", S.SP_DialogYesButton)
        self.act_calibration = self._action("打印校准测试页", self.export_calibration)
        self.act_add_page = self._action("新增一页", self._add_blank_page, "Ctrl+Shift+N")
        self.act_upload_stem = self._action("上传题干图片", self._upload_selected_stem,
                                           "Ctrl+Shift+I", S.SP_DialogOpenButton)
        self.act_new_question = self._action("新增题目", self._add_question_dialog,
                                             "Ctrl+Shift+A")
        self.act_q_prev_page = self._action("题目上一页",
                                           lambda: self._move_selected_slot(-1, None))
        self.act_q_next_page = self._action("题目下一页",
                                           lambda: self._move_selected_slot(1, None))
        self.act_q_left = self._action("题目移到左栏",
                                       lambda: self._move_selected_slot(0, "L"))
        self.act_q_right = self._action("题目移到右栏",
                                        lambda: self._move_selected_slot(0, "R"))
        self.act_move_next_page = self.act_q_next_page
        self.act_auto_layout = self._action("恢复自动排版", self._reset_manual_layout)
        self.act_help = self._action("使用说明", self.show_help, "F1")
        self.act_about = self._action("关于", self.show_about)
        self.act_quit = self._action("退出", self.close)
        self.act_debug = QAction("显示机器定位调试层", self, checkable=True)
        self.act_debug.toggled.connect(self._on_debug_action)
        self.zoom_label = QLabel("100%")
        self.zoom_label.setAlignment(Qt.AlignCenter)
        self.zoom_label.setMinimumWidth(48)

    def _build_menus_toolbar(self) -> None:
        menubar = self.menuBar()
        file_menu = menubar.addMenu("文件(&F)")
        for a in (self.act_new, self.act_open, self.act_save, self.act_save_as):
            file_menu.addAction(a)
        file_menu.addSeparator()
        file_menu.addAction(self.act_export_pdf)
        file_menu.addAction(self.act_calibration)
        file_menu.addSeparator()
        file_menu.addAction(self.act_quit)
        edit_menu = menubar.addMenu("编辑(&E)")
        edit_menu.addAction(self.act_undo)
        edit_menu.addAction(self.act_redo)
        edit_menu.addSeparator()
        edit_menu.addAction(self.act_new_question)
        edit_menu.addAction(self.act_q_prev_page)
        edit_menu.addAction(self.act_q_next_page)
        edit_menu.addAction(self.act_q_left)
        edit_menu.addAction(self.act_q_right)
        edit_menu.addAction(self.act_upload_stem)
        edit_menu.addAction(self.act_add_page)
        edit_menu.addAction(self.act_auto_layout)
        view_menu = menubar.addMenu("视图(&V)")
        view_menu.addAction(self.act_zoom_in)
        view_menu.addAction(self.act_zoom_out)
        view_menu.addAction(self.act_fit)
        view_menu.addSeparator()
        view_menu.addAction(self.act_prev_page)
        view_menu.addAction(self.act_next_page)
        view_menu.addSeparator()
        view_menu.addAction(self.act_debug)
        help_menu = menubar.addMenu("帮助(&H)")
        help_menu.addAction(self.act_help)
        help_menu.addAction(self.act_about)

        toolbar = QToolBar("主工具栏")
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBar(toolbar)
        for a in (self.act_new, self.act_open, self.act_save, self.act_save_as,
                  self.act_undo, self.act_redo):
            toolbar.addAction(a)
        toolbar.addSeparator()
        toolbar.addAction(self.act_prev_page)
        toolbar.addAction(self.act_next_page)
        toolbar.addAction(self.act_add_page)
        toolbar.addSeparator()
        toolbar.addAction(self.act_fit)
        toolbar.addAction(self.act_zoom_out)
        toolbar.addWidget(self.zoom_label)
        toolbar.addAction(self.act_zoom_in)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        toolbar.addWidget(spacer)
        toolbar.addAction(self.act_export_pdf)

        topic_bar = QToolBar("题目工具")
        topic_bar.setMovable(False)
        topic_bar.setToolButtonStyle(Qt.ToolButtonTextOnly)
        topic_bar.addWidget(QLabel("  题目工具："))
        topic_bar.addAction(self.act_q_prev_page)
        topic_bar.addAction(self.act_q_next_page)
        topic_bar.addAction(self.act_q_left)
        topic_bar.addAction(self.act_q_right)
        topic_bar.addSeparator()
        topic_bar.addAction(self.act_new_question)
        topic_bar.addAction(self.act_upload_stem)
        topic_bar.addAction(self.act_add_page)
        topic_bar.addAction(self.act_auto_layout)
        self.addToolBarBreak()
        self.addToolBar(topic_bar)

    def _connect(self) -> None:
        self.panel.edit.connect(self._on_panel_edit)
        self.panel.selectSubjective.connect(self._select_from_panel)
        self.view.questionSelected.connect(self._select_from_view)
        self.view.questionContextRequested.connect(self._show_question_context_menu)
        self.view.selectionCleared.connect(self.clear_selection)
        self.view.zoomChanged.connect(lambda p: self.zoom_label.setText(f"{p}%"))
        self.view.on_drag_start = self._drag_start
        self.view.on_drag_move = self._drag_move
        self.view.on_drag_end = self._drag_end
        self.view.on_stem_start = self._stem_start
        self.view.on_stem_resize_start = self._stem_start
        self.view.on_stem_move = self._stem_move
        self.view.on_stem_end = self._stem_end
        self.view.hoverChanged.connect(self._on_hover_changed)
        self.view.currentPageChanged.connect(self._on_current_page)

    # ---------------------------------------------------------------- 编辑
    def _on_panel_edit(self, op: str, value) -> None:
        if op == "debug":
            self.act_debug.blockSignals(True)
            self.act_debug.setChecked(bool(value))
            self.act_debug.blockSignals(False)
            self.view.set_debug(bool(value))
            return
        if op == "calibration":
            self.export_calibration()
            return
        if op == "auto_rows":
            self._auto_fit_rows()
            return
        if op == "refresh_hint":
            self.statusBar().showMessage(str(value), 4000)
            return
        label = "修改设置"
        try:
            if op == "basic":
                key, val = value
                label = "修改基本信息"
                self._commit(label, lambda: setattr(self.project, key, val))
            elif op == "student_digits":
                label = "修改学号位数"
                self._commit(label, lambda: setattr(self.project, "student_digits", int(value)))
            elif op == "handwrite":
                label = "切换手写学号行"
                self._commit(label, lambda: setattr(self.project, "student_handwrite_row", bool(value)))
            elif op == "obj_count":
                kind, count = value
                label = f"修改{self.project.section(kind).label}题量"
                self._commit(label, lambda: self.project.set_objective_count(kind, int(count)))
            elif op == "obj_score":
                kind, score = value
                label = "修改客观题分值"
                self._commit(label, lambda: setattr(self.project.section(kind),
                                                    "score_per_question", float(score)))
            elif op == "obj_options":
                kind, text = value
                labels = [p for p in re.split(r"[,，、;；\s]+", text) if p]
                if not labels:
                    return
                label = "修改选项标签"
                self._commit(label, lambda: self.project.set_option_labels(kind, labels))
            elif op == "sub_add":
                self._add_subjective(str(value))
            elif op == "sub_add_batch":
                kind, count = value
                self._add_subjective_batch(str(kind), int(count))
            elif op == "sub_remove":
                self._remove_subjective(str(value))
            elif op == "sub_move":
                qid, delta = value
                if qid:
                    self._commit("移动主观题",
                                 lambda: self.project.move_subjective_by_id(str(qid), int(delta)))
            elif op == "sub_new_page":
                qid, flag = value
                if qid:
                    self._set_subjective_field(str(qid), "start_new_page", bool(flag))
                else:
                    self.statusBar().showMessage("请先在左侧主观题列表选中一道题。", 5000)
            elif op == "sub_field":
                qid, field, val = value
                self._set_subjective_field(qid, field, val)
            elif op == "blank_pages":
                self._commit("修改末尾空白页",
                             lambda: setattr(self.project, "blank_pages", int(value)))
            elif op == "new_question":
                self._add_question_dialog()
            elif op == "slot_move":
                delta, column = value
                self._move_selected_slot(int(delta), column)
            elif op == "clear_slots":
                self._reset_manual_layout()
            elif op == "stem_upload":
                self._upload_stem(str(value))
            elif op == "stem_clear":
                self._clear_stem(str(value))
            elif op == "stem_width":
                qid, width = value
                self._set_stem_width(str(qid), float(width))
            elif op == "paper":
                key, val = value
                label = "修改纸张设置"
                def apply_paper():
                    setattr(self.project.paper_spec, key, float(val))
                    self.project.paper_spec.sanitize()
                self._commit(label, apply_paper)
            elif op == "rows":
                label = "修改每排题数"
                self._commit(label, lambda: setattr(self.project.layout_options,
                                                    "rows_per_line", int(value)))
            elif op == "slack":
                label = "切换首页左栏接排"
                self._commit(label, lambda: setattr(self.project.layout_options,
                                                    "first_page_subjective_slack", bool(value)))
            elif op == "fill_last":
                self._commit("切换栏末撑满",
                             lambda: setattr(self.project.layout_options,
                                             "fill_last_block", bool(value)))
        except Exception as exc:  # 防止面板异常破坏模型
            QMessageBox.warning(self, "无法应用修改", str(exc))
            self.panel.refresh(self.project)

    @staticmethod
    def _same_content(a: dict, b: dict) -> bool:
        """忽略 revision 比较项目内容，避免无操作产生撤销记录。"""
        return {k: v for k, v in a.items() if k != "revision"} == \
               {k: v for k, v in b.items() if k != "revision"}

    def _commit(self, label: str, fn) -> None:
        before = self.project.to_dict()
        try:
            fn()
            self.project.touch()
            self.project.normalize()
        except Exception:
            self.project = Project.from_dict(before)
            raise
        after = self.project.to_dict()
        if self._same_content(after, before):
            self.project.revision = before["revision"]
            self.panel.refresh(self.project)
            return
        self.history.push(after, label)
        self._relayout(refresh_panel=True)

    def _add_subjective(self, kind: str) -> None:
        new_id = None
        before = self.project.to_dict()
        q = self.project.add_subjective(kind)
        new_id = q.id
        self.project.touch()
        self.history.push(self.project.to_dict(), "新增主观题")
        self.selected_qid = new_id
        self._relayout(refresh_panel=True)
        self._focus_question(new_id)

    def _focus_question(self, qid: str) -> None:
        q = self.layout.question_layout(qid)
        if q is not None:
            self.current_page = q.page_index
            self.view.goto_page(q.page_index)

    def _add_subjective_batch(self, kind: str, count: int) -> None:
        before = self.project.to_dict()
        last = None
        for _ in range(max(1, count)):
            last = self.project.add_subjective(kind)
        self.project.touch()
        self.history.push(self.project.to_dict(), "批量新增主观题")
        if last:
            self.selected_qid = last.id
        self._relayout(refresh_panel=True)
        if last:
            self._focus_question(last.id)

    def _remove_subjective(self, qid: str) -> None:
        q = next((x for x in self.project.subjective_questions if x.id == qid), None)
        if q is None:
            return
        self.project.remove_subjective_by_id(qid)
        if self.selected_qid == q.id:
            self.selected_qid = None
        self.history.push(self.project.to_dict(), "删除主观题")
        self._relayout(refresh_panel=True)

    def _set_subjective_field(self, qid: str, field: str, value) -> None:
        q = next((x for x in self.project.subjective_questions if x.id == qid), None)
        if q is None:
            return
        before = self.project.to_dict()
        if field == "kind":
            q.kind = str(value)
            q.height_mm = max(q.min_height_mm, q.height_mm)
        elif field == "score":
            score = float(value)
            if not math.isfinite(score):
                return
            q.score = max(0.0, score)
        elif field == "height_mm":
            height = float(value)
            if not math.isfinite(height):
                return
            q.height_mm = max(q.min_height_mm, height)
        elif field == "hint":
            q.hint = str(value)
        elif field == "start_new_page":
            q.start_new_page = bool(value)
        else:
            return
        self.project.touch()
        if self._same_content(self.project.to_dict(), before):
            self.project.revision = before["revision"]
            self.panel.refresh(self.project)
            return
        self.history.push(self.project.to_dict(), "修改主观题")
        self._relayout(refresh_panel=True)

    def _auto_fit_rows(self) -> None:
        from app.model.template_spec import objective_row_width, page_frame
        inner = page_frame(self.project.paper_spec, 1).column("L").inner_rect
        chosen = 10
        for preset in (20, 15, 10):
            if objective_row_width(self.project.paper_spec, preset) <= inner.w + 1e-6:
                chosen = preset
                break
        self._commit(f"每排改为 {chosen} 题",
                     lambda: setattr(self.project.layout_options, "rows_per_line", chosen))
        self.statusBar().showMessage(f"已将客观题排版设为每排 {chosen} 题。", 4000)

    # ---------------------------------------------------------------- 布局/选择
    def _relayout(self, *, refresh_panel: bool = True) -> None:
        self.layout = build_layout(self.project)
        self.view.set_layout(self.layout)
        self.view.set_errors(self.layout.errors)
        if self.selected_qid and self.layout.question_layout(self.selected_qid) is None:
            self.selected_qid = None
        self.view.set_selected({self.selected_qid} if self.selected_qid else set())
        if refresh_panel:
            self.panel.refresh(self.project)
            if self.selected_qid:
                self.panel.select_question(self.selected_qid)
        self._update_actions()
        self._update_status()
        self._update_title()

    def _select_from_view(self, qid: str) -> None:
        self.selected_qid = qid
        self.view.set_selected({qid})
        self.panel.select_question(qid)
        self._update_actions()
        self._update_status()

    def _select_from_panel(self, qid: str) -> None:
        if qid == self.selected_qid:
            return
        self.selected_qid = qid
        self.view.set_selected({qid})
        self.panel.select_question(qid)
        q = self.layout.question_layout(qid)
        if q is not None:
            self.current_page = q.page_index
            self.view.goto_page(q.page_index)
        self._update_actions()
        self._update_status()

    def clear_selection(self) -> None:
        self.selected_qid = None
        self.view.set_selected(set())
        self._update_actions()
        self._update_status()

    def _on_current_page(self, page: int) -> None:
        self.current_page = page
        self._update_actions()

    def _goto_page(self, page: int) -> None:
        page = max(1, min(self.layout.page_count, page))
        self.current_page = page
        self.view.goto_page(page)
        self._update_status()

    def _on_hover_changed(self, boundary_id: str) -> None:
        if boundary_id:
            b = self.layout.boundary_layout(boundary_id)
            if b:
                self.statusBar().showMessage(
                    "拖动此分隔线可调整相邻题目高度（Esc 取消，步长 0.5 mm）。", 3000)

    # ---------------------------------------------------------------- 拖动
    def _drag_start(self, boundary_id: str) -> bool:
        try:
            self.drag_session = DragSession(self.project, self.layout, boundary_id)
            self.view.set_drag_text(None)
            self.act_undo.setEnabled(False)
            self.act_redo.setEnabled(False)
            return True
        except Exception as exc:
            self.statusBar().showMessage(f"无法拖动：{exc}", 4000)
            return False

    def _drag_move(self, delta_mm: float) -> None:
        session = self.drag_session
        if session is None:
            return
        preview = session.preview(delta_mm)
        if preview is None:
            return
        self.layout = preview.layout
        self.view.set_layout(preview.layout, preserve_view=True)
        self.view.set_errors(preview.layout.errors)
        self.view.set_selected({self.selected_qid} if self.selected_qid else set())
        self.view.set_drag_text(preview.text)
        self.view.set_hover_boundary(session.boundary.id)
        self.status_height.setText(preview.text)

    def _drag_end(self, commit: bool) -> None:
        session = self.drag_session
        self.drag_session = None
        if session is None:
            return
        if commit:
            heights = session.final_heights()
            before = self.project.to_dict()
            changed = False
            for q in self.project.subjective_questions:
                if q.id in heights:
                    new_h = max(q.min_height_mm, heights[q.id])
                    if abs(new_h - q.height_mm) > 1e-9:
                        q.height_mm = new_h
                        changed = True
            if changed:
                self.project.touch()
                self.history.push(self.project.to_dict(), "拖动分隔线")
                self._relayout(refresh_panel=True)
            else:
                self.layout = session.original_layout
                self.view.set_layout(self.layout)
                self.view.set_errors(self.layout.errors)
                self.view.set_selected({self.selected_qid} if self.selected_qid else set())
                self.project.revision = before["revision"]
        else:
            self.layout = session.original_layout
            self.view.set_layout(self.layout)
            self.view.set_selected({self.selected_qid} if self.selected_qid else set())
        self.view.set_drag_text(None)
        self.view.set_hover_boundary(None)
        self._update_actions()
        self._update_status()

    # ---------------------------------------------------------------- 题干图片
    def _upload_stem(self, qid: str | None) -> None:
        q = next((x for x in self.project.subjective_questions if x.id == qid), None)
        if q is None:
            self.statusBar().showMessage("请先在左侧主观题列表选中一道题，然后上传题干图片。", 6000)
            return
        last_dir = self.settings.value("last_image_dir",
                                       self.settings.value("last_dir", str(Path.home()), type=str),
                                       type=str)
        path, _ = QFileDialog.getOpenFileName(
            self, "选择题干图片", last_dir,
            "图片 (*.png *.jpg *.jpeg *.bmp *.webp);;所有文件 (*)")
        if not path:
            return
        try:
            data = Path(path).read_bytes()
        except OSError as exc:
            QMessageBox.critical(self, "无法读取图片", str(exc))
            return
        if len(data) > 12 * 1024 * 1024:
            QMessageBox.warning(self, "图片过大", "请选择小于 12 MB 的图片。")
            return
        image = QImage()
        if not image.loadFromData(data) or image.isNull():
            QMessageBox.warning(self, "图片无效", "无法识别该图片格式。")
            return
        self.settings.setValue("last_image_dir", str(Path(path).parent))
        suffix = Path(path).suffix.lower()
        mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "bmp": "image/bmp",
                "webp": "image/webp"}.get(suffix.lstrip("."), "image/png")
        self._apply_stem_image(qid, data, mime)

    def _apply_stem_image(self, qid: str, data: bytes, mime: str = "image/png") -> None:
        q = next((x for x in self.project.subjective_questions if x.id == qid), None)
        if q is None:
            return
        image = QImage()
        if not image.loadFromData(data) or image.isNull():
            QMessageBox.warning(self, "图片无效", "无法识别该图片格式。")
            return
        block = self.layout.question_layout(qid)
        block_w = block.rect.w if block else 140.0
        block_h = block.rect.h if block else 60.0
        ratio = image.height() / max(1, image.width())
        width = min(80.0, max(20.0, block_w - 24.0))
        height = width * ratio
        if height > block_h - 20.0:
            height = max(8.0, block_h - 20.0)
            width = height / max(1e-6, ratio)
        q.stem_image_data = base64.b64encode(data).decode("ascii")
        q.stem_image_mime = mime
        q.stem_rect = [12.0, 10.0, round(width, 3), round(height, 3)]
        self.project.touch()
        self.history.push(self.project.to_dict(), "上传题干图片")
        self.selected_qid = qid
        self._relayout(refresh_panel=True)
        self._focus_question(qid)

        self.statusBar().showMessage("拖动图片可移动位置；拖动四角蓝色控制点可等比缩放。", 6000)

    def _clear_stem(self, qid: str | None) -> None:
        q = next((x for x in self.project.subjective_questions if x.id == qid), None)
        if q is None or not q.has_stem_image:
            return
        q.stem_image_data = ""
        q.stem_rect = None
        self.project.touch()
        self.history.push(self.project.to_dict(), "清除题干图片")
        self._relayout(refresh_panel=True)

    def _set_stem_width(self, qid: str | None, width_mm: float) -> None:
        q = next((x for x in self.project.subjective_questions if x.id == qid), None)
        if q is None or not q.has_stem_image:
            return
        raw = base64.b64decode(q.stem_image_data)
        image = QImage.fromData(raw)
        if image.isNull():
            return
        block = self.layout.question_layout(qid)
        if block is None:
            return
        ratio = image.height() / max(1, image.width())
        width = max(2.0, min(width_mm, block.rect.w - 4.0))
        height = width * ratio
        if height > block.rect.h - 4.0:
            height = block.rect.h - 4.0
            width = height / max(1e-6, ratio)
        sr = block.stem_image_rect
        old = [sr.x - block.rect.x, sr.y - block.rect.y, sr.w, sr.h]
        x = max(2.0, min(old[0], block.rect.w - width - 2.0))
        y = max(2.0, min(old[1], block.rect.h - height - 2.0))
        rect = [round(v, 3) for v in (x, y, width, height)]
        if all(abs(a - b) < 1e-3 for a, b in zip(old, rect)):
            self._update_actions()
            return
        q.stem_rect = rect
        self.project.touch()
        self.history.push(self.project.to_dict(), "调整题干图片宽度")
        self._relayout(refresh_panel=True)

    def _stem_start(self, qid: str, resize_handle: str | None = None) -> bool:
        try:
            self.stem_session = StemDragSession(self.project, self.layout, qid, resize_handle)
            if getattr(self, "_question_menu", None) is not None:
                self._question_menu.hide()
            self.act_undo.setEnabled(False)
            self.act_redo.setEnabled(False)
            return True
        except Exception as exc:
            self.statusBar().showMessage(f"无法拖动图片：{exc}", 4000)
            return False

    def _stem_move(self, dx: float, dy: float) -> None:
        session = getattr(self, "stem_session", None)
        if session is None:
            return
        layout = session.preview(dx, dy)
        if layout is None:
            return
        self.layout = layout
        self.view.set_layout(layout, preserve_view=True)
        self.view.set_errors(layout.errors)
        self.view.set_selected({session.question_id})
        rect = session.final_rect()
        if rect:
            message = (f"题干图片大小：{rect[2]:.1f} × {rect[3]:.1f} mm"
                       if session.resize_handle else
                       f"题干图片位置：({rect[0]:.1f}, {rect[1]:.1f}) mm")
            self.statusBar().showMessage(message + "　Esc 取消", 1000)

    def _stem_end(self, commit: bool) -> None:
        session = getattr(self, "stem_session", None)
        self.stem_session = None
        if session is None:
            return
        if commit:
            rect = session.final_rect()
            original = session.start_rel
            if rect and any(abs(rect[i] - original[i]) > 1e-9 for i in range(4)):
                q = next((x for x in self.project.subjective_questions
                          if x.id == session.question_id), None)
                if q is not None:
                    q.stem_rect = [round(v, 3) for v in rect]
                    self.project.touch()
                    label = "缩放题干图片" if session.resize_handle else "拖动题干图片"
                    self.history.push(self.project.to_dict(), label)
                    self._relayout(refresh_panel=True)
                    self._update_actions()
                    return
        self.layout = session.original_layout
        self.view.set_layout(self.layout)
        self.view.set_errors(self.layout.errors)
        self.view.set_selected({self.selected_qid} if self.selected_qid else set())
        self._update_actions()
        self._update_status()

    def _add_question_dialog(self) -> None:
        dialog = AddQuestionDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        kind = dialog.kind
        if dialog.category == "objective":
            section = self.project.section(kind)
            before = self.project.to_dict()
            self.project.set_objective_count(kind, section.count + 1)
            new_qid = section.question_ids[-1]
            self.history.push(self.project.to_dict(), "新增客观题")
            self.selected_qid = new_qid
            self._relayout(refresh_panel=True)
            self._update_actions()
            return
        before = self.project.to_dict()
        q = self.project.add_subjective(kind, dialog.score, dialog.height_mm)
        if self.project.has_manual_slots():
            blocks = [b for p in self.layout.pages for b in p.subjective_blocks]
            if blocks:
                # Keep a newly added question in its own type group.  Using
                # the last visual block here can anchor a new fill question
                # after a later short/calculation question and make the
                # following non-fill block appear to be squeezed.  The
                # layout engine can then reflow the following questions and
                # advance them to the next page when the current column is
                # full.
                last = next((block for block in reversed(blocks)
                             if block.kind == kind), blocks[-1])
                q.slot_page = last.page_index
                q.slot_column = "R" if last.column_id.endswith("-R") else "L"
        self.project.touch()
        self.history.push(self.project.to_dict(), "新增主观题")
        self.selected_qid = q.id
        self._relayout(refresh_panel=True)
        self._focus_question(q.id)
        self._update_actions()

    def _reset_manual_layout(self) -> None:
        if not self.project.has_manual_slots():
            self.statusBar().showMessage("当前已经是自动排版。", 3000)
            return
        before = self.project.to_dict()
        self.project.clear_manual_slots()
        self.project.touch()
        if self.project.to_dict() == before:
            return
        self.history.push(self.project.to_dict(), "恢复自动排版")
        self._relayout(refresh_panel=True)
        self.statusBar().showMessage("已恢复自动排版；所有题目按题号顺序重新分页。", 5000)

    def _move_selected_slot(self, delta_page: int, column: str | None) -> None:
        qid = self.selected_qid
        if not qid or not any(q.id == qid for q in self.project.subjective_questions):
            self.statusBar().showMessage("请先在左侧主观题列表选中一道题。", 5000)
            return
        block = self.layout.question_layout(qid)
        if block is None:
            self.statusBar().showMessage("该题当前没有可移动的版面位置。", 5000)
            return
        ordered = [q for _number, q in self.project.numbered_subjective()]
        index = next(i for i, q in enumerate(ordered) if q.id == qid)
        page = max(1, block.page_index + int(delta_page))
        side = column or ("L" if delta_page else
                          ("R" if block.column_id.endswith("-R") else "L"))
        current_side = "R" if block.column_id.endswith("-R") else "L"
        previous = self.layout.question_layout(ordered[index - 1].id) if index else None
        if previous is not None:
            previous_key = (previous.page_index,
                            1 if previous.column_id.endswith("-R") else 0)
            target_key = (page, 1 if side == "R" else 0)
            if target_key < previous_key and column is None and delta_page < 0 \
                    and page == previous.page_index:
                side = "R"
                target_key = (page, 1)
            if target_key < previous_key:
                self.statusBar().showMessage(
                    "目标栏位在前一道题之前，会打乱题号顺序；请先移动前一道题。", 6000)
                return
        if page == block.page_index and side == current_side:
            self.statusBar().showMessage("题目位置没有变化。", 3000)
            return
        before = self.project.to_dict()
        self.project.materialize_slots_from_layout(self.layout)
        q = ordered[index]
        self.project.touch()
        q.slot_page = page
        q.slot_column = side
        q.start_new_page = False
        target_key = (page, 1 if side == "R" else 0)
        for later in ordered[index + 1:]:
            later_key = (later.slot_page or 1, 1 if later.slot_column == "R" else 0)
            if later_key < target_key:
                later.slot_page = target_key[0]
                if later_key[0] == target_key[0] or target_key[1] == 1:
                    later.slot_column = "R" if target_key[1] else "L"
                later_key = (later.slot_page, 1 if later.slot_column == "R" else 0)
            target_key = later_key
        if self.project.to_dict() == before:
            self.statusBar().showMessage("题目位置没有变化。", 3000)
            return
        self.history.push(self.project.to_dict(), "移动题目位置")
        self._relayout(refresh_panel=True)
        self._update_actions()
        placed = self.layout.question_layout(qid)
        if placed is not None:
            page = placed.page_index
            side = "R" if placed.column_id.endswith("-R") else "L"
        side_name = "左栏" if side == "L" else "右栏"
        self.statusBar().showMessage(f"已将题目移到第 {page} 页{side_name}。", 5000)

    def _show_question_context_menu(self, qid: str, global_pos) -> None:
        if not any(q.id == qid for q in self.project.subjective_questions):
            return
        if self.selected_qid != qid:
            self._select_from_view(qid)
        if getattr(self, "_question_menu", None) is not None:
            self._question_menu.hide()
        block = self.layout.question_layout(qid)
        if block is None:
            return
        side = "右栏" if block.column_id.endswith("-R") else "左栏"
        actions = [
            ("↑  上一页", self.act_q_prev_page),
            ("↓  下一页", self.act_q_next_page),
            ("←  移到左栏", self.act_q_left),
            ("→  移到右栏", self.act_q_right),
            ("上传题干图片", self.act_upload_stem),
        ]
        card = QuestionActionCard(f"{self.project.display_number(qid)} · 移动题目",
                                  f"当前在第 {block.page_index} 页{side}", actions, self)
        self._question_menu = card
        card.show_at(global_pos)

    def _upload_selected_stem(self) -> None:
        qid = self.selected_qid
        if not qid or not any(q.id == qid for q in self.project.subjective_questions):
            self.statusBar().showMessage("请先在左侧主观题列表选中一道题，然后上传题干图片。", 6000)
            return
        self._upload_stem(qid)

    def _add_blank_page(self) -> None:
        self._commit("新增空白答题页",
                     lambda: setattr(self.project, "blank_pages",
                                     min(10, self.project.blank_pages + 1)))
        self.statusBar().showMessage("已在末尾新增 1 页空白答题页；可在“分页与空白页”中调整。", 5000)

    def _move_selected_to_next_page(self) -> None:
        qid = self.selected_qid
        if not qid or not any(q.id == qid for q in self.project.subjective_questions):
            self.statusBar().showMessage("请先在主观题列表中选中一道题。", 4000)
            return
        self._set_subjective_field(qid, "start_new_page", True)
        self.statusBar().showMessage("该题已设置为从下一页左栏开始。", 4000)

    def _on_debug_action(self, checked: bool) -> None:
        self.view.set_debug(checked)
        self.panel.debug_check.blockSignals(True)
        self.panel.debug_check.setChecked(checked)
        self.panel.debug_check.blockSignals(False)

    # ---------------------------------------------------------------- 状态
    def _update_status(self) -> None:
        self.status_pages.setText(f"共 {self.layout.page_count} 页")
        self.status_score.setText(
            f"总分 {self.project.total_score:g} / 目标 {self.project.target_total_score:g}")
        if self.selected_qid:
            number = self.project.display_number(self.selected_qid)
            q = self.layout.question_layout(self.selected_qid)
            item = self.project.major_index_map().get(self.selected_qid)
            label = item[0].name if item else ""
            if q is not None and hasattr(q, "answer_roi"):
                self.status_selected.setText(f"当前题：{number}（{label}）")
                self.status_height.setText(f"题高 {q.rect.h:.1f} mm")
            else:
                self.status_selected.setText(f"当前题：{number}（{label}）")
                self.status_height.setText("")
        else:
            self.status_selected.setText("未选择题目")
            self.status_height.setText("")
        if self.layout.errors:
            first = self.layout.errors[0]
            where = f"（第{first.page_index}页）" if first.page_index else ""
            msg = first.message if len(first.message) <= 34 else first.message[:33] + "…"
            self.status_error.setText(f"错误：{msg}{where}")
            self.status_error.setToolTip("\n".join(i.message for i in self.layout.errors))
            self.status_error.setStyleSheet("color:#c62828;")
        elif self.layout.warnings:
            first = self.layout.warnings[0]
            msg = first.message if len(first.message) <= 34 else first.message[:33] + "…"
            self.status_error.setText(f"提示：{msg}")
            self.status_error.setToolTip("\n".join(i.message for i in self.layout.warnings))
            self.status_error.setStyleSheet("color:#b35c00;")
        else:
            self.status_error.setText("")
            self.status_error.setToolTip("")
            self.status_error.setStyleSheet("color:#2f7d32;")

    def _update_actions(self) -> None:
        self.act_undo.setEnabled(self.history.can_undo)
        self.act_redo.setEnabled(self.history.can_redo)
        self.act_undo.setToolTip(
            f"撤销：{self.history.undo_label}" if self.history.can_undo else "撤销")
        self.act_redo.setToolTip(
            f"重做：{self.history.redo_label}" if self.history.can_redo else "重做")
        self.act_prev_page.setEnabled(self.current_page > 1)
        self.act_next_page.setEnabled(self.current_page < self.layout.page_count)
        subjective_selected = bool(self.selected_qid) and any(
            q.id == self.selected_qid for q in self.project.subjective_questions)
        for action in (self.act_move_next_page, self.act_upload_stem,
                       self.act_q_prev_page, self.act_q_next_page,
                       self.act_q_left, self.act_q_right):
            action.setEnabled(subjective_selected)
        hint = "" if subjective_selected else "请先在左侧主观题列表选中一道题"
        self.act_move_next_page.setToolTip(hint or "把所选题移到下一页左栏，后续题目按顺序接续")
        self.act_upload_stem.setToolTip(hint or "为所选题上传题干图片，可在预览中拖动")
        block = self.layout.question_layout(self.selected_qid) if subjective_selected else None
        rect = getattr(block, "stem_image_rect", None)
        self.panel.set_stem_image_state(self.selected_qid if rect is not None else None, rect)

    def _update_title(self) -> None:
        name = self.current_path.name if self.current_path else "未命名项目"
        self.setWindowTitle(f"{APP_NAME} — {name}[*]")
        self.setWindowModified(self.history.dirty)

    # ---------------------------------------------------------------- 文件
    def _confirm_discard(self) -> bool:
        if not self.history.dirty:
            return True
        ret = QMessageBox.warning(
            self, "未保存的修改", "当前项目有未保存的修改，是否保存？",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if ret == QMessageBox.Save:
            return self.save_project()
        return ret == QMessageBox.Discard

    def new_project(self) -> None:
        if not self._confirm_discard():
            return
        self.project = Project.default()
        self.current_path = None
        self.history.reset(self.project.to_dict())
        self.selected_qid = None
        self._relayout(refresh_panel=True)
        self.view.set_zoom_percent(100)
        self.current_page = 1

    def open_project(self) -> None:
        if not self._confirm_discard():
            return
        last_dir = self.settings.value("last_dir", str(Path.home()), type=str)
        path, _ = QFileDialog.getOpenFileName(self, "打开项目", last_dir,
                                              "简阅项目 (*.jypaper);;所有文件 (*)")
        if not path:
            return
        try:
            project = load_project(path)
        except ProjectFormatError as exc:
            QMessageBox.critical(self, "无法打开项目", str(exc))
            return
        self.project = project
        self.current_path = Path(path)
        self.settings.setValue("last_dir", str(self.current_path.parent))
        self.history.reset(project.to_dict())
        self.selected_qid = None
        self.current_page = 1
        self._relayout(refresh_panel=True)
        self.view.set_zoom_percent(100)
        self.statusBar().showMessage(f"已打开 {self.current_path.name}", 4000)

    def save_project(self) -> bool:
        if self.current_path is None:
            return self.save_project_as()
        try:
            save_project(self.project, self.current_path)
        except OSError as exc:
            QMessageBox.critical(self, "保存失败", str(exc))
            return False
        self.history.mark_saved()
        self._update_title()
        self.statusBar().showMessage(f"已保存 {self.current_path.name}", 4000)
        return True

    def save_project_as(self) -> bool:
        last_dir = self.settings.value("last_dir", str(Path.home()), type=str)
        default = str(Path(last_dir) / f"{sanitize_filename(self.project.course_name)}.jypaper")
        path, _ = QFileDialog.getSaveFileName(self, "另存为", default, "简阅项目 (*.jypaper)")
        if not path:
            return False
        self.current_path = Path(path)
        self.settings.setValue("last_dir", str(self.current_path.parent))
        return self.save_project()

    # ---------------------------------------------------------------- 导出
    def _issues_text(self, issues: list[ValidationIssue]) -> str:
        lines = []
        for issue in issues[:12]:
            prefix = "错误" if issue.severity == "error" else "提示"
            where = f"（第 {issue.page_index} 页）" if issue.page_index else ""
            lines.append(f"· {prefix}{where}：{issue.message}")
        if len(issues) > 12:
            lines.append(f"……共 {len(issues)} 条")
        return "\n".join(lines)

    def _export_path(self) -> str | None:
        last_dir = self.settings.value("last_export_dir",
                                       self.settings.value("last_dir", str(Path.home()), type=str),
                                       type=str)
        base = f"{sanitize_filename(self.project.course_name)}_{self.project.variant}卷.pdf"
        path, _ = QFileDialog.getSaveFileName(
            self, "导出 PDF", str(Path(last_dir) / base), "PDF 文件 (*.pdf)")
        if not path:
            return None
        self.settings.setValue("last_export_dir", str(Path(path).parent))
        return path

    def export(self) -> None:
        self.layout = build_layout(self.project)
        if self.layout.errors:
            QMessageBox.critical(self, "无法导出",
                                 "版面校验未通过：\n\n" + self._issues_text(self.layout.errors))
            self._update_status()
            return
        warnings = self.layout.warnings
        if warnings:
            ret = QMessageBox.warning(
                self, "导出前确认",
                "存在需要确认的提示：\n\n" + self._issues_text(warnings) +
                "\n\n是否继续导出？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ret != QMessageBox.Yes:
                return
        path = self._export_path()
        if not path:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            bundle = export_pdf_only(self.layout, path, allow_warnings=True)
            message = (f"已导出：\n{bundle.pdf.path}\n\n"
                       f"页数：{bundle.pdf.page_count}　"
                       f"尺寸：{bundle.pdf.width_mm:g}×{bundle.pdf.height_mm:g} mm")
        except (ExportBlocked, ExportWarningRequired) as exc:
            QMessageBox.critical(self, "无法导出", self._issues_text(exc.issues))
            return
        except Exception as exc:
            QMessageBox.critical(self, "导出失败", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        box = QMessageBox(QMessageBox.Information, "导出完成", message, parent=self)
        open_btn = box.addButton("打开文件夹", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Ok)
        box.exec()
        if box.clickedButton() is open_btn:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))
        self.statusBar().showMessage("导出完成。", 5000)

    def export_calibration(self) -> None:
        last_dir = self.settings.value("last_dir", str(Path.home()), type=str)
        path, _ = QFileDialog.getSaveFileName(
            self, "保存打印校准测试页", str(Path(last_dir) / "简阅_打印校准页.pdf"),
            "PDF 文件 (*.pdf)")
        if not path:
            return
        try:
            out = export_calibration_pdf(path, self.project.paper_spec)
        except Exception as exc:
            QMessageBox.critical(self, "校准页导出失败", str(exc))
            return
        QMessageBox.information(self, "校准页已导出",
                                f"已生成：\n{out}\n\n打印时请选择 100% 原始尺寸，"
                                "并测量标尺是否为 100 mm。")

    # ---------------------------------------------------------------- 帮助
    def show_help(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("使用说明")
        dialog.resize(720, 560)
        layout = QVBoxLayout(dialog)
        text = QTextBrowser()
        text.setHtml("""
        <h2>简阅 · 试卷生成器</h2>
        <h3>快速流程</h3>
        <ol>
          <li><b>新建</b>或打开项目，在左侧填写学校、课程、班级、考试时长与卷型。</li>
          <li>设置<b>学号位数</b>与<b>客观题</b>题量（单选/多选/判断）及每题分值。</li>
          <li>在<b>主观题</b>列表新增题目，设置题型、分值与整块高度（含题号带）。</li>
          <li>需要换页：勾选题目行“新页”或点“所选题移到下一页”；需要空白答题页：在“分页与空白页”点“+ 新增一页”。</li>
          <li>需要题图：选中题目 →“上传题干图片”，在右侧预览中按住图片拖动到题块内任意位置。</li>
          <li>在右侧预览中<b>上下拖动</b>主观题之间的分隔线调整高度；Esc 取消，Ctrl+Z 撤销。</li>
          <li><b>保存</b>项目（.jypaper），或导出 <b>PDF</b>。</li>
        </ol>
        <h3>版式规则</h3>
        <p>首页左半栏只放客观题，每排 20 题，最多 5 排（100 题）；第一道主观题从右半栏或以后开始。题号由大题号（一、二、三…）和每大题内的小题号组成，评分表随题量/题型自动更新。</p>
        <h3>打印要求</h3>
        <p>务必使用“实际大小/100%”打印 364×257 mm 纸张，禁止“适合纸张”缩放；先打印校准测试页并测量标尺。正文宋体、标题黑体、数字 Times New Roman，与教务处模板一致。</p>
        <h3>机器定位协议</h3>
        <p>每页四角 5×5 mm 全局标记；每个客观题横排左右两侧定位带；每道客观题题号上方左右 1.2×1.6 mm 独立锚点；主观题每条分隔线左右 4×2.5 mm 黑块（位于整栏题目框内部）。</p>
        <h3>注意</h3>
        <p>预览中的蓝色框、定位调试层与拖动提示只用于编辑，不会写入印刷 PDF。项目文件只保存学号区结构，不保存学生实际学号。</p>
        """)
        layout.addWidget(text)
        btn = QPushButton("关闭")
        btn.clicked.connect(dialog.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(btn)
        layout.addLayout(row)
        dialog.exec()

    def show_about(self) -> None:
        QMessageBox.about(self, "关于",
                          f"<b>{APP_NAME}</b><br>版本 {APP_VERSION}<br><br>"
                          "面向简阅自动阅卷系统的标准化答题卷生成器。<br>"
                          "完全离线运行；Python + PySide6 + QPdfWriter 矢量输出。")

    # ---------------------------------------------------------------- 窗口
    def undo(self) -> None:
        state = self.history.undo()
        if state is None:
            return
        self.project = Project.from_dict(state)
        self._relayout(refresh_panel=True)

    def redo(self) -> None:
        state = self.history.redo()
        if state is None:
            return
        self.project = Project.from_dict(state)
        self._relayout(refresh_panel=True)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape and self.stem_session is not None:
            self._stem_end(False)
            event.accept()
            return
        if event.key() == Qt.Key_Escape and self.drag_session is not None:
            self._drag_end(False)
            event.accept()
            return
        super().keyPressEvent(event)

    def _restore_settings(self) -> None:
        if self._settings_disabled:
            return
        geo = self.settings.value("window_geometry")
        if geo is not None:
            self.restoreGeometry(geo)

    def closeEvent(self, event) -> None:
        if not self._confirm_discard():
            event.ignore()
            return
        if not self._settings_disabled:
            self.settings.setValue("window_geometry", self.saveGeometry())
        event.accept()
