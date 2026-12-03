"""Compact action card shown beside a selected subjective question."""
from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QFrame, QGraphicsDropShadowEffect, QGridLayout, QLabel, QPushButton,
    QVBoxLayout,
)


class QuestionActionCard(QFrame):
    def __init__(self, title: str, location: str, actions: list[tuple[str, object]],
                 parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setObjectName("questionActionPopup")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        card = QFrame(self)
        card.setObjectName("questionActionCard")
        card.setFixedWidth(262)
        outer.addWidget(card)
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(22)
        shadow.setOffset(0, 5)
        shadow.setColor(QColor(24, 43, 64, 60))
        card.setGraphicsEffect(shadow)

        content = QVBoxLayout(card)
        content.setContentsMargins(16, 15, 16, 14)
        content.setSpacing(8)
        heading = QLabel(title)
        heading.setObjectName("questionActionTitle")
        content.addWidget(heading)
        caption = QLabel(location)
        caption.setObjectName("questionActionCaption")
        content.addWidget(caption)

        grid = QGridLayout()
        grid.setContentsMargins(0, 4, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        for index, (label, action) in enumerate(actions[:4]):
            button = QPushButton(label)
            button.setObjectName("questionMoveButton")
            button.setFixedHeight(38)
            button.setEnabled(action.isEnabled())
            button.clicked.connect(lambda _checked=False, a=action: self._choose(a))
            grid.addWidget(button, index // 2, index % 2)
        content.addLayout(grid)

        if len(actions) > 4:
            secondary = QPushButton(actions[4][0])
            secondary.setObjectName("questionSecondaryButton")
            secondary.setFixedHeight(34)
            secondary.setEnabled(actions[4][1].isEnabled())
            secondary.clicked.connect(
                lambda _checked=False, a=actions[4][1]: self._choose(a))
            content.addWidget(secondary)

        self.setStyleSheet("""
            QFrame#questionActionCard {
                background: #ffffff;
                border: 1px solid #dce5ed;
                border-radius: 14px;
            }
            QLabel#questionActionTitle {
                color: #16324b;
                font-size: 14px;
                font-weight: 600;
                border: none;
            }
            QLabel#questionActionCaption {
                color: #6a7d8e;
                font-size: 12px;
                border: none;
            }
            QPushButton#questionMoveButton {
                background: #f1f6fa;
                color: #174a6d;
                border: 1px solid #e0ebf2;
                border-radius: 8px;
                font-size: 12px;
                font-weight: 600;
                padding: 0 8px;
                text-align: left;
            }
            QPushButton#questionMoveButton:hover {
                background: #e1f1fc;
                border-color: #a8d2ee;
            }
            QPushButton#questionMoveButton:pressed {
                background: #cde7f8;
            }
            QPushButton#questionSecondaryButton {
                background: transparent;
                color: #397196;
                border: none;
                border-radius: 7px;
                font-size: 12px;
                padding: 0 8px;
                text-align: left;
            }
            QPushButton#questionSecondaryButton:hover {
                background: #f1f6fa;
            }
        """)

    def _choose(self, action) -> None:
        self.hide()
        action.trigger()

    def show_at(self, global_pos: QPoint) -> None:
        self.adjustSize()
        screen = QGuiApplication.screenAt(global_pos) or QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            x = max(area.left(), min(global_pos.x(), area.right() - self.width()))
            y = max(area.top(), min(global_pos.y(), area.bottom() - self.height()))
            global_pos = QPoint(x, y)
        self.move(global_pos)
        self.show()
