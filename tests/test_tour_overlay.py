from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QMainWindow, QWidget, QHBoxLayout, QToolButton
from desktop.tour_overlay import MenuTourOverlay


def test_native_spotlights_follow_real_menu_and_quick_buttons(qapp):
    window = QMainWindow()
    bar = window.menuBar()
    menus = {key: bar.addMenu(label) for key, label in (('files','文件'),('history','编辑'),('help','帮助'))}
    corner = QWidget(bar)
    row = QHBoxLayout(corner)
    buttons = {}
    for key in ('pdf','undo','redo'):
        buttons[key] = QToolButton(corner)
        buttons[key].setText(key)
        row.addWidget(buttons[key])
    bar.setCornerWidget(corner)
    window.resize(1000,700)
    overlay = MenuTourOverlay(bar,menus,buttons)
    window.show();qapp.processEvents()
    try:
        overlay.highlight('files')
        assert overlay.isVisible()
        assert overlay.highlights()[0].contains(bar.actionGeometry(menus['files'].menuAction()).center())
        overlay.highlight('history')
        assert len(overlay.highlights()) == 3
        for key in ('undo','redo'):
            center=buttons[key].mapTo(bar,buttons[key].rect().center())
            assert any(r.contains(center) for r in overlay.highlights())
        overlay.highlight('pdf')
        window.resize(700,500);qapp.processEvents()
        assert overlay.geometry()==bar.rect()
        assert overlay.highlights()[0].contains(buttons['pdf'].mapTo(bar,buttons['pdf'].rect().center()))
        overlay.highlight('body')
        assert overlay.highlights()==[] and overlay.isVisible()
        overlay.highlight('')
        assert not overlay.isVisible()
    finally:
        window.close()
