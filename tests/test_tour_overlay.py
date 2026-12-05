from PySide6.QtGui import QAction
from desktop.quick_actions import LeftQuickActions, quick_icon
from PySide6.QtWidgets import QMainWindow
from desktop.tour_overlay import MenuTourOverlay


def test_native_spotlights_follow_real_menu_and_quick_buttons(qapp):
    window = QMainWindow()
    bar = window.menuBar()
    menus = {key: bar.addMenu(label) for key, label in (('files','文件'),('history','编辑'),('help','帮助'))}
    actions = {key: QAction(key,window) for key in ('pdf','undo','redo')}
    toolbar = LeftQuickActions(bar,actions)
    buttons = toolbar.buttons
    window.resize(1000,700)
    overlay = MenuTourOverlay(bar,menus,buttons)
    window.show();qapp.processEvents()
    try:
        assert toolbar.x()>bar.actionGeometry(menus['help'].menuAction()).right()
        assert toolbar.geometry().right()<window.width()//2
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


def test_left_quick_actions_follow_added_menus_and_retain_actions(qapp):
    window = QMainWindow()
    bar = window.menuBar()
    bar.addMenu('文件')
    actions = {key: QAction(key,window) for key in ('pdf','undo','redo')}
    toolbar = LeftQuickActions(bar,actions)
    window.resize(1000,650)
    window.show();qapp.processEvents()
    try:
        before = toolbar.x()
        help_menu = bar.addMenu('帮助')
        qapp.processEvents()
        assert toolbar.x()>before
        assert toolbar.x()>bar.actionGeometry(help_menu.menuAction()).right()
        x = toolbar.x()
        window.resize(1440,950);qapp.processEvents()
        assert toolbar.x()==x
        assert toolbar.geometry().right()<500
        triggered=[]
        actions['pdf'].triggered.connect(lambda:triggered.append(True))
        toolbar.buttons['pdf'].click()
        assert triggered==[True]
        actions['pdf'].setEnabled(False)
        assert not toolbar.buttons['pdf'].isEnabled()
        assert toolbar.buttons['pdf'].accessibleName()=='导出 PDF'
        assert not quick_icon('pdf').pixmap(48,48).isNull()
    finally:
        window.close()
