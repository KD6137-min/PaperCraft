from __future__ import annotations

from app.ui.dialogs import AddQuestionDialog


def test_add_question_dialog_chooses_type_and_defaults(qapp) -> None:
    dlg = AddQuestionDialog()
    assert dlg.kind == "single" and dlg.category == "objective"
    idx = next(i for i in range(dlg.type_combo.count())
               if dlg.type_combo.itemData(i)[0] == "fill")
    dlg.type_combo.setCurrentIndex(idx)
    assert dlg.kind == "fill" and dlg.category == "subjective"
    assert dlg.score > 0 and dlg.height_mm > 0
    idx = next(i for i in range(dlg.type_combo.count())
               if dlg.type_combo.itemData(i)[0] == "judge")
    dlg.type_combo.setCurrentIndex(idx)
    assert dlg.kind == "judge" and dlg.category == "objective"
