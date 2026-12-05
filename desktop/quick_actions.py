"""Left-aligned native quick actions with original, font-independent SVG icons."""
from PySide6.QtCore import QByteArray, QEvent, QRectF, QSize, QTimer, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QToolButton, QWidget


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
        self._queued = False
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 2, 4, 2)
        row.setSpacing(4)
        separator = QFrame(self)
        separator.setFixedSize(1, 18)
        separator.setStyleSheet('background: #d9dee4;')
        row.addWidget(separator)
        row.addSpacing(5)
        self.buttons = {}
        for key, label in (('pdf', '导出 PDF'), ('undo', '撤销'), ('redo', '重做')):
            action = actions[key]
            action.setIcon(quick_icon(key))
            button = QToolButton(self)
            button.setDefaultAction(action)
            button.setIconSize(QSize(24, 24))
            button.setFixedSize(34, 34)
            button.setToolButtonStyle(Qt.ToolButtonIconOnly)
            button.setAutoRaise(True)
            button.setAccessibleName(label)
            button.setStyleSheet('QToolButton {border: 0; border-radius: 5px; background: transparent;} QToolButton:hover:enabled {background: #e8edf2;} QToolButton:pressed:enabled {background: #dae2ea;} QToolButton:focus {border: 1px solid #83ac9c;}')
            row.addWidget(button)
            self.buttons[key] = button
        menu_bar.setMinimumHeight(self.sizeHint().height())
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
        right = max((bar.actionGeometry(a).right() + 1 for a in bar.actions() if a.isVisible()), default=0)
        size = self.sizeHint()
        self.setGeometry(right + 4, max(0, (bar.height() - size.height()) // 2), size.width(), size.height())
