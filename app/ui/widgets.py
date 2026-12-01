"""滚动友好的输入控件：未获得焦点时不响应滚轮，避免左侧面板滚动误改数值。"""
from __future__ import annotations

from PySide6.QtWidgets import QAbstractScrollArea, QComboBox, QDoubleSpinBox, QSpinBox


def _scroll_ancestor(widget, event) -> bool:
    """把未聚焦控件的滚轮事件转给外层滚动面板。"""
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QAbstractScrollArea):
            bar = parent.verticalScrollBar()
            bar.setValue(bar.value() - event.angleDelta().y())
            return True
        parent = parent.parentWidget()
    return False


class _NoWheelMixin:
    """必须在控件上单击（获得焦点且鼠标未移出）后，滚轮才允许调值。"""

    def _armed(self) -> bool:
        return bool(getattr(self, "_wheel_armed", False))

    def _wheel(self, event, super_wheel) -> None:
        if self._armed() and self.hasFocus():
            super_wheel(event)
        elif _scroll_ancestor(self, event):
            event.accept()
        else:
            event.ignore()

    def mousePressEvent(self, event) -> None:
        self._wheel_armed = True
        super().mousePressEvent(event)

    def leaveEvent(self, event) -> None:
        self._wheel_armed = False
        super().leaveEvent(event)

    def focusOutEvent(self, event) -> None:
        self._wheel_armed = False
        super().focusOutEvent(event)


class NoWheelSpinBox(_NoWheelMixin, QSpinBox):
    def wheelEvent(self, event) -> None:
        self._wheel(event, super().wheelEvent)


class NoWheelDoubleSpinBox(_NoWheelMixin, QDoubleSpinBox):
    def wheelEvent(self, event) -> None:
        self._wheel(event, super().wheelEvent)


class NoWheelComboBox(_NoWheelMixin, QComboBox):
    def wheelEvent(self, event) -> None:
        self._wheel(event, super().wheelEvent)
