"""基于项目快照的撤销/重做栈；每次拖动只产生一条记录。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class HistoryEntry:
    state: dict[str, Any]
    label: str


class History:
    def __init__(self, initial: dict[str, Any]):
        self._states: list[HistoryEntry] = [HistoryEntry(initial, "初始状态")]
        self._index = 0
        self._saved_index = 0

    @property
    def index(self) -> int:
        return self._index

    @property
    def can_undo(self) -> bool:
        return self._index > 0

    @property
    def can_redo(self) -> bool:
        return self._index < len(self._states) - 1

    @property
    def dirty(self) -> bool:
        return self._index != self._saved_index

    @property
    def undo_label(self) -> str:
        return self._states[self._index].label if self.can_undo else ""

    @property
    def redo_label(self) -> str:
        return self._states[self._index + 1].label if self.can_redo else ""

    def reset(self, state: dict[str, Any]) -> None:
        self._states = [HistoryEntry(state, "初始状态")]
        self._index = 0
        self._saved_index = 0

    def push(self, state: dict[str, Any], label: str) -> bool:
        if state == self._states[self._index].state:
            return False
        del self._states[self._index + 1:]
        self._states.append(HistoryEntry(state, label))
        self._index = len(self._states) - 1
        if len(self._states) > 200:
            drop = len(self._states) - 200
            self._states = self._states[drop:]
            self._index -= drop
            self._saved_index = max(0, self._saved_index - drop)
        return True

    def undo(self) -> dict[str, Any] | None:
        if not self.can_undo:
            return None
        self._index -= 1
        return self._states[self._index].state

    def redo(self) -> dict[str, Any] | None:
        if not self.can_redo:
            return None
        self._index += 1
        return self._states[self._index].state

    def mark_saved(self) -> None:
        self._saved_index = self._index
