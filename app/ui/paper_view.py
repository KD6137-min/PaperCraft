"""右侧多页预览：矢量绘制、缩放、选择、悬停与拖动分隔线。"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import QGraphicsItem, QGraphicsScene, QGraphicsView

from app.layout.types import LayoutResult, PageLayout
from app.render.draw_page import U, draw_page

BASE_SCALE = 96.0 / 25.4 / U  # 100% 时 1 绘制单位对应的屏幕像素
PAGE_GAP_UNITS = 140.0        # 页间距 14 mm
MIN_ZOOM = 25
MAX_ZOOM = 400


class PageItem(QGraphicsItem):
    def __init__(self, layout: LayoutResult, page: PageLayout):
        super().__init__()
        self.layout = layout
        self.page = page
        self.debug = False
        self.selected_ids: set[str] = set()
        self.hover_boundary_id: str | None = None
        self.drag_text: str | None = None
        self.error_qids: set[str] = set()
        self.page_error = False
        self.setFlag(QGraphicsItem.ItemClipsToShape, False)

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, self.page.frame.width_mm * U,
                      self.page.frame.height_mm * U)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.save()
        painter.setPen(QPen(QColor(150, 150, 150), 0.5))
        painter.setBrush(QBrush(QColor(255, 255, 255)))
        painter.drawRect(self.boundingRect().adjusted(-2, -2, 2, 2))
        draw_page(painter, self.layout, self.page, debug=self.debug,
                  selected_ids=self.selected_ids,
                  hover_boundary_id=self.hover_boundary_id,
                  drag_text=self.drag_text, preview=True)
        if self.error_qids or self.page_error:
            painter.setRenderHint(QPainter.Antialiasing, True)
            err_pen = QPen(QColor(200, 40, 40), 0.7 * U)
            for q in self.page.objective_questions:
                if q.question_id in self.error_qids:
                    painter.setPen(err_pen)
                    painter.setBrush(QColor(220, 40, 40, 28))
                    r = q.question_rect
                    painter.drawRect(QRectF(r.x * U, r.y * U, r.w * U, r.h * U))
            for b in self.page.subjective_blocks:
                if b.question_id in self.error_qids:
                    painter.setPen(err_pen)
                    painter.setBrush(QColor(220, 40, 40, 20))
                    r = b.rect
                    painter.drawRect(QRectF(r.x * U, r.y * U, r.w * U, r.h * U))
            if self.page_error:
                painter.setPen(err_pen)
                painter.setBrush(Qt.NoBrush)
                painter.drawRect(self.boundingRect().adjusted(3, 3, -3, -3))
        painter.restore()

    def update_state(self, *, debug: bool, selected_ids: set[str],
                     hover: str | None, drag_text: str | None,
                     error_qids: set[str] | None = None,
                     page_error: bool = False) -> None:
        self.debug = debug
        self.selected_ids = selected_ids
        self.hover_boundary_id = hover
        self.drag_text = drag_text
        self.error_qids = set(error_qids or ())
        self.page_error = page_error
        self.update()


class PaperView(QGraphicsView):
    questionSelected = Signal(str)
    selectionCleared = Signal()
    zoomChanged = Signal(int)
    hoverChanged = Signal(str)
    currentPageChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setBackgroundBrush(QBrush(QColor(226, 228, 231)))
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing |
                            QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorViewCenter)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        # 卷面水平方向固定居中，不允许左右平移；只保留垂直翻页与缩放
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self._items: list[PageItem] = []
        self._layout: LayoutResult | None = None
        self._zoom = 100
        self._debug = False
        self._selected_ids: set[str] = set()
        self._hover_boundary: str | None = None
        self._drag_text: str | None = None
        self._error_qids: dict[int, set[str]] = {}
        self._error_pages: set[int] = set()
        self._dragging = False
        self._press_y = 0.0
        self._drag_boundary_id: str | None = None
        self._drag_started = False

        self.on_drag_start = None   # callable(boundary_id) -> bool
        self.on_drag_move = None    # callable(delta_mm) -> None
        self.on_drag_end = None     # callable(commit: bool) -> None
        self.on_stem_start = None   # callable(question_id) -> bool
        self.on_stem_move = None    # callable(dx_mm, dy_mm) -> None
        self.on_stem_end = None     # callable(commit: bool) -> None
        self._stem_dragging = False
        self._stem_question_id: str | None = None
        self._stem_press = QPointF()
        self._stem_press_scene = QPointF()
        self.verticalScrollBar().valueChanged.connect(self._emit_current_page)

    # ---------- 布局 ----------
    def set_layout(self, layout: LayoutResult, *, preserve_view: bool = True) -> None:
        center = self.mapToScene(self.viewport().rect().center()) if preserve_view else None
        self._layout = layout
        if len(self._items) != len(layout.pages):
            self._scene.clear()
            self._items = []
            y = 0.0
            for page in layout.pages:
                item = PageItem(layout, page)
                item.setPos(0, y)
                self._scene.addItem(item)
                self._items.append(item)
                y += page.frame.height_mm * U + PAGE_GAP_UNITS
            margin = 200.0
            page_w = layout.project.paper_spec.width_mm * U
            self._scene.setSceneRect(QRectF(0, -margin / 2, page_w, y + margin))
        else:
            for item, page in zip(self._items, layout.pages):
                item.layout = layout
                item.page = page
        self._apply_item_state()
        if preserve_view and center is not None:
            self.centerOn(center)
        self.viewport().update()

    def _apply_item_state(self) -> None:
        for item in self._items:
            item.update_state(debug=self._debug, selected_ids=self._selected_ids,
                              hover=self._hover_boundary, drag_text=self._drag_text,
                              error_qids=self._error_qids.get(item.page.page_index, set()),
                              page_error=item.page.page_index in self._error_pages)
        self.viewport().update()

    @property
    def layout(self) -> LayoutResult | None:
        return self._layout

    def set_debug(self, enabled: bool) -> None:
        self._debug = bool(enabled)
        self._apply_item_state()

    def set_selected(self, question_ids: set[str] | list[str] | None) -> None:
        self._selected_ids = set(question_ids or [])
        self._apply_item_state()

    def set_hover_boundary(self, boundary_id: str | None) -> None:
        if boundary_id == self._hover_boundary:
            return
        self._hover_boundary = boundary_id
        self._apply_item_state()
        self.hoverChanged.emit(boundary_id or "")

    def set_errors(self, issues) -> None:
        qids: dict[int, set[str]] = {}
        pages: set[int] = set()
        for issue in issues:
            if getattr(issue, "severity", "") != "error":
                continue
            if issue.page_index:
                if issue.question_id:
                    qids.setdefault(issue.page_index, set()).add(issue.question_id)
                else:
                    pages.add(issue.page_index)
        self._error_qids = qids
        self._error_pages = pages
        self._apply_item_state()

    def set_drag_text(self, text: str | None) -> None:
        self._drag_text = text
        self._apply_item_state()

    # ---------- 缩放 ----------
    @property
    def zoom_percent(self) -> int:
        return self._zoom

    def set_zoom_percent(self, percent: int) -> None:
        percent = max(MIN_ZOOM, min(MAX_ZOOM, int(percent)))
        if percent == self._zoom:
            return
        center_y = self.mapToScene(self.viewport().rect().center()).y()
        self._zoom = percent
        scale = BASE_SCALE * percent / 100.0
        self.resetTransform()
        self.scale(scale, scale)
        if self._layout:
            page_w = self._layout.project.paper_spec.width_mm * U
            self.centerOn(page_w / 2.0, center_y)
        self.zoomChanged.emit(percent)

    def zoom_in(self) -> None:
        steps = [25, 33, 50, 67, 75, 100, 125, 150, 200, 250, 300, 400]
        for value in steps:
            if value > self._zoom:
                self.set_zoom_percent(value)
                return
        self.set_zoom_percent(400)

    def zoom_out(self) -> None:
        steps = [400, 300, 250, 200, 150, 125, 100, 75, 67, 50, 33, 25]
        for value in steps:
            if value < self._zoom:
                self.set_zoom_percent(value)
                return
        self.set_zoom_percent(25)

    def fit_page(self) -> None:
        if not self._layout:
            return
        page = self._layout.pages[0]
        w = page.frame.width_mm * U
        h = page.frame.height_mm * U
        vw = max(200, self.viewport().width() - 40)
        vh = max(200, self.viewport().height() - 40)
        scale = min(vw / w, vh / h)
        percent = max(MIN_ZOOM, min(MAX_ZOOM, int(round(scale / BASE_SCALE * 100))))
        self._zoom = percent
        self.resetTransform()
        self.scale(scale, scale)
        self.zoomChanged.emit(percent)

    def _emit_current_page(self) -> None:
        if not self._items:
            return
        center = self.mapToScene(self.viewport().rect().center()).y()
        best = 1
        best_dist = float("inf")
        for index, item in enumerate(self._items, start=1):
            rect = item.mapToScene(item.boundingRect()).boundingRect()
            dist = abs(rect.center().y() - center)
            if dist < best_dist:
                best_dist = dist
                best = index
        if best != getattr(self, "_current_page", 0):
            self._current_page = best
            self.currentPageChanged.emit(best)

    def goto_page(self, page_index: int) -> None:
        if not self._items or not (1 <= page_index <= len(self._items)):
            return
        item = self._items[page_index - 1]
        rect = item.mapToScene(item.boundingRect()).boundingRect()
        self.centerOn(rect.center().x(), rect.center().y())

    # ---------- 交互 ----------
    def _page_at(self, scene_pos: QPointF) -> PageItem | None:
        for item in self._items:
            if item.boundingRect().translated(item.pos()).contains(scene_pos):
                return item
        return None

    def _local_mm(self, item: PageItem, scene_pos: QPointF) -> tuple[float, float]:
        local = item.mapFromScene(scene_pos)
        return local.x() / U, local.y() / U

    def _find_boundary(self, scene_pos: QPointF) -> tuple[PageItem, object] | None:
        if not self._layout:
            return None
        item = self._page_at(scene_pos)
        if item is None:
            return None
        x, y = self._local_mm(item, scene_pos)
        scale = max(1e-6, self.transform().m11())
        tol_mm = max(1.2, 9.0 / scale / U)
        for b in item.page.boundaries:
            if not b.draggable:
                continue
            col = item.page.frame.column("R" if b.column_id.endswith("-R") else "L")
            if col.rect.x <= x <= col.rect.right and abs(y - b.y) <= tol_mm:
                return item, b
        return None

    def _stem_at(self, scene_pos: QPointF):
        item = self._page_at(scene_pos)
        if item is None:
            return None
        x, y = self._local_mm(item, scene_pos)
        for b in item.page.subjective_blocks:
            if b.has_stem_image and b.stem_image_rect is not None and \
                    b.stem_image_rect.contains_point(x, y):
                return item, b
        return None

    def _question_at(self, scene_pos: QPointF) -> str | None:
        item = self._page_at(scene_pos)
        if item is None:
            return None
        x, y = self._local_mm(item, scene_pos)
        for b in item.page.subjective_blocks:
            if b.rect.contains_point(x, y):
                return b.question_id
        for q in item.page.objective_questions:
            if q.question_rect.contains_point(x, y):
                return q.question_id
        return None

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._layout:
            scene_pos = self.mapToScene(event.position().toPoint())
            stem_hit = self._stem_at(scene_pos)
            if stem_hit is not None:
                _item, block = stem_hit
                self.questionSelected.emit(block.question_id)
                started = False
                if self.on_stem_start:
                    started = bool(self.on_stem_start(block.question_id))
                if started:
                    self._stem_dragging = True
                    self._stem_question_id = block.question_id
                    self._stem_press_scene = scene_pos
                    self.setFocus(Qt.MouseFocusReason)
                    self.viewport().setCursor(Qt.ClosedHandCursor)
                    event.accept()
                    return
            hit = self._find_boundary(scene_pos)
            if hit is not None:
                item, boundary = hit
                self._drag_boundary_id = boundary.id
                self._press_y = scene_pos.y()
                started = False
                if self.on_drag_start:
                    started = bool(self.on_drag_start(boundary.id))
                if started:
                    self._dragging = True
                    self._drag_started = True
                    self.setFocus(Qt.MouseFocusReason)
                    self.set_hover_boundary(boundary.id)
                    self.viewport().setCursor(Qt.SizeVerCursor)
                    event.accept()
                    return
            qid = self._question_at(scene_pos)
            if qid:
                self.questionSelected.emit(qid)
            else:
                self.selectionCleared.emit()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._stem_dragging:
            scene = self.mapToScene(event.position().toPoint())
            dx = (scene.x() - self._stem_press_scene.x()) / U
            dy = (scene.y() - self._stem_press_scene.y()) / U
            if self.on_stem_move:
                self.on_stem_move(dx, dy)
            event.accept()
            return
        if self._dragging:
            y = self.mapToScene(event.position().toPoint()).y()
            delta_mm = (y - self._press_y) / U
            if self.on_drag_move:
                self.on_drag_move(delta_mm)
            event.accept()
            return
        scene_pos = self.mapToScene(event.position().toPoint())
        if self._stem_at(scene_pos) is not None:
            self.viewport().setCursor(Qt.SizeAllCursor)
            self.set_hover_boundary(None)
        else:
            hit = self._find_boundary(scene_pos)
            if hit is not None:
                self.viewport().setCursor(Qt.SizeVerCursor)
                self.set_hover_boundary(hit[1].id)
            else:
                self.viewport().setCursor(Qt.ArrowCursor)
                self.set_hover_boundary(None)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._stem_dragging and event.button() == Qt.LeftButton:
            self._stem_dragging = False
            if self.on_stem_end:
                self.on_stem_end(True)
            self._stem_question_id = None
            self.viewport().setCursor(Qt.ArrowCursor)
            event.accept()
            return
        if self._dragging and event.button() == Qt.LeftButton:
            self._dragging = False
            if self.on_drag_end:
                self.on_drag_end(True)
            self._drag_started = False
            self._drag_boundary_id = None
            self.viewport().setCursor(Qt.ArrowCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape and self._stem_dragging:
            self._stem_dragging = False
            if self.on_stem_end:
                self.on_stem_end(False)
            self._stem_question_id = None
            self.viewport().setCursor(Qt.ArrowCursor)
            event.accept()
            return
        if event.key() == Qt.Key_Escape and self._dragging:
            self._dragging = False
            if self.on_drag_end:
                self.on_drag_end(False)
            self._drag_started = False
            self._drag_boundary_id = None
            self.viewport().setCursor(Qt.ArrowCursor)
            event.accept()
            return
        super().keyPressEvent(event)

    def wheelEvent(self, event) -> None:
        # 水平滚轮/倾斜滚轮一律忽略，避免卷面左右漂移
        if event.modifiers() & Qt.ControlModifier:
            self.zoom_in() if event.angleDelta().y() > 0 else self.zoom_out()
            event.accept()
            return
        delta = event.angleDelta().y()
        if delta:
            bar = self.verticalScrollBar()
            bar.setValue(bar.value() - delta)
        event.accept()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
