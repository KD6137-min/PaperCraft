"""Left-aligned native quick actions with original, font-independent SVG icons."""
from PySide6.QtCore import QByteArray, QEvent, QRectF, QSize, QTimer, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QToolButton, QWidget
from app.render.fonts import ui_families


# Scoped to the desktop menu, never the answer card's print fonts.
MENU_STYLE = """
QMenuBar {
    background: #f8faf9; color: #34433d;
    font-size: 15px; font-weight: 500;
    padding: 5px 8px 6px 8px; spacing: 4px;
    border-bottom: 1px solid #dfe7e2;
}
QMenuBar::item {
    background: transparent; padding: 6px 14px; border-radius: 6px;
}
QMenuBar::item:selected { background: #e7efea; }
QMenuBar::item:pressed { background: #dce9e1; }
QMenu {
    background: #ffffff; color: #34433d; font-size: 14px;
    padding: 6px; border: 1px solid #dfe7e2;
}
QMenu::item { padding: 7px 28px 7px 12px; border-radius: 4px; }
QMenu::item:selected { background: #e7efea; }
QMenu::item:disabled { color: #a6b1aa; }
QMenu::separator { height: 1px; background: #e7ece9; margin: 5px 6px; }
"""


# Original geometry, not copied from an office vendor's icon assets.
ICON_BODIES = {
    'pdf': '<path d="M6 2.5h8l4.5 4.5v14.5H6z" fill="#fff" stroke="#8b96a5" stroke-width="1.3" stroke-linejoin="round"/>'
           '<path d="M14 2.5V7h4.5" fill="#f5f6f8" stroke="#8b96a5" stroke-width="1.3" stroke-linejoin="round"/>'
           '<rect x="1.5" y="10.5" width="21" height="10" rx="2" fill="#d83c43"/>'
           '<path d="M5 18v-5h1.5a1.25 1.25 0 0 1 0 2.5H5m5 2.5v-5h1a2.5 2.5 0 0 1 0 5h-1m6 0v-5h3m-3 2.5h2.5" fill="none" stroke="white" stroke-width="1.15" stroke-linecap="round" stroke-linejoin="round"/>',
    'undo': '<path d="M8 5 3.5 9.5 8 14M4 9.5h10a5.5 5.5 0 0 1 0 11h-3" fill="none" stroke="#526171" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    'redo': '<path d="m16 5 4.5 4.5L16 14m4-4.5H10a5.5 5.5 0 0 0 0 11h3" fill="none" stroke="#526171" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
}


def quick_icon(key):
    renderer = QSvgRenderer(QByteArray(('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">' + ICON_BODIES[key] + '</svg>').encode()))
    icon = QIcon()
    for scale in (1, 2, 3):
        for mode, opacity in ((QIcon.Normal, 1.0), (QIcon.Disabled, 0.42)):
            pix = QPixmap(24 * scale, 24 * scale)
            pix.setDevicePixelRatio(scale)
            pix.fill(Qt.transparent)
            painter = QPainter(pix)
            painter.setOpacity(opacity)
            renderer.render(painter, QRectF(0, 0, 24, 24))
            painter.end()
            icon.addPixmap(pix, mode)
    return icon


class LeftQuickActions(QWidget):
    """Follow the last native menu title instead of anchoring to a window corner."""
    def __init__(self, menu_bar, actions):
        super().__init__(menu_bar)
        self.menu_bar = menu_bar
        font = menu_bar.font()
        font.setFamilies(ui_families())
        menu_bar.setFont(font)
        menu_bar.setStyleSheet(MENU_STYLE)
        self._queued = False
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 2, 4, 2)
        row.setSpacing(4)
        separator = QFrame(self)
        separator.setFixedSize(1, 20)
        separator.setStyleSheet('background: #d6dfd9;')
        row.addWidget(separator)
        row.addSpacing(5)
        self.buttons = {}
        for key, label in (('pdf', '导出 PDF'), ('undo', '撤销'), ('redo', '重做')):
            action = actions[key]
            action.setIcon(quick_icon(key))
            button = QToolButton(self)
            button.setDefaultAction(action)
            button.setIconSize(QSize(22, 22))
            button.setFixedSize(32, 32)
            button.setToolButtonStyle(Qt.ToolButtonIconOnly)
            button.setAutoRaise(True)
            button.setAccessibleName(label)
            button.setStyleSheet('QToolButton {border: 0; border-radius: 6px; background: transparent;} QToolButton:hover:enabled {background: #e7efea;} QToolButton:pressed:enabled {background: #dce9e1;} QToolButton:focus {border: 1px solid #83ac9c;}')
            row.addWidget(button)
            self.buttons[key] = button
        menu_bar.setMinimumHeight(max(44, self.sizeHint().height()))
        menu_bar.installEventFilter(self)
        self.queue_position()
        self.show()

    def queue_position(self):
        if not self._queued:
            self._queued = True
            QTimer.singleShot(0, self.position_after_menus)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Resize, QEvent.Show, QEvent.LayoutRequest, QEvent.ActionAdded,
                            QEvent.ActionRemoved, QEvent.ActionChanged, QEvent.FontChange, QEvent.StyleChange):
            self.queue_position()
        return False

    def position_after_menus(self):
        self._queued = False
        bar = self.menu_bar
        rects = [bar.actionGeometry(a) for a in bar.actions() if a.isVisible()]
        right = max((rect.right() + 1 for rect in rects), default=0)
        size = self.sizeHint()
        # Native menu items may not occupy the full menu-bar height. Align to
        # their actual center rather than placing buttons on a separate baseline.
        center = rects[0].top() + rects[0].height() / 2 if rects else bar.height() / 2
        self.setGeometry(right + 6, max(0, round(center - size.height() / 2)), size.width(), size.height())
