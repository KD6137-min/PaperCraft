"""Read-only spotlight over actual native menu controls (not an HTML imitation)."""
from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QRegion
from PySide6.QtWidgets import QWidget


class MenuTourOverlay(QWidget):
    def __init__(self, menu_bar, menus, buttons):
        super().__init__(menu_bar)
        self.menu_bar, self.menus, self.buttons = menu_bar, menus, buttons
        self.target = ''
        self.setFocusPolicy(Qt.NoFocus)
        self.setAccessibleName('新手引导：顶部菜单高亮')
        menu_bar.installEventFilter(self)
        self.hide()

    def highlight(self, target):
        self.target = target
        self.setGeometry(self.menu_bar.rect())
        self.setVisible(bool(target))
        self.raise_()
        self.update()

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Resize, QEvent.LayoutRequest):
            self.setGeometry(self.menu_bar.rect())
            self.raise_()
            self.update()
        return False

    def highlights(self):
        rects = []
        if self.target in self.menus:
            rects.append(self.menu_bar.actionGeometry(self.menus[self.target].menuAction()))
        keys = ('undo', 'redo') if self.target == 'history' else ('pdf',) if self.target == 'pdf' else ()
        for key in keys:
            button = self.buttons[key]
            rects.append(QRect(button.mapTo(self.menu_bar, QPoint()), button.size()))
        return [r.adjusted(-1, 0, 1, 0).intersected(self.rect().adjusted(1, 1, -1, -1)) for r in rects]

    def paintEvent(self, event):
        painter = QPainter(self)
        region = QRegion(self.rect())
        for rect in self.highlights():
            region = region.subtracted(QRegion(rect))
        painter.setClipRegion(region)
        painter.fillRect(self.rect(), QColor(12, 23, 35, 175))
        painter.setClipping(False)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor('#ffc45c'), 2))
        for rect in self.highlights():
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 4, 4)
