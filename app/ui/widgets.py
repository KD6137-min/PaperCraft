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
    def _wheel(self, event, super_wheel) -> None:
        if self.hasFocus():
            super_wheel(event)
        elif _scroll_ancestor(self, event):
            event.accept()
        else:
            event.ignore()


class NoWheelSpinBox(_NoWheelMixin, QSpinBox):
    def wheelEvent(self, event) -> None:
        self._wheel(event, super().wheelEvent)


class NoWheelDoubleSpinBox(_NoWheelMixin, QDoubleSpinBox):
    def wheelEvent(self, event) -> None:
        self._wheel(event, super().wheelEvent)


class NoWheelComboBox(_NoWheelMixin, QComboBox):
    def wheelEvent(self, event) -> None:
        self._wheel(event, super().wheelEvent)
