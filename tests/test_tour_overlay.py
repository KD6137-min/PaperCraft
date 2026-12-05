from PySide6.QtCore import QPoint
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


def test_menu_text_and_icons_are_centered_and_readable(qapp):
    window = QMainWindow()
    bar = window.menuBar()
    for label in ('文件', '编辑', '帮助'):
        bar.addMenu(label)
    actions = {key: QAction(key, window) for key in ('pdf', 'undo', 'redo')}
    toolbar = LeftQuickActions(bar, actions)
    window.show()
    try:
        for width in (1000, 1440, 1100):
            window.resize(width, 700)
            qapp.processEvents()
            assert bar.font().pixelSize() == 15
            assert bar.height() >= 44
            item = bar.actionGeometry(bar.actions()[0])
            center = item.y() + item.height() / 2
            # Balanced top/bottom breathing room, allowing the one-pixel divider.
            assert abs(item.top() - (bar.height() - item.y() - item.height())) <= 3
            for button in toolbar.buttons.values():
                top = button.mapTo(bar, QPoint()).y()
                assert abs(top + button.height() / 2 - center) <= 1
                assert top >= 0 and top + button.height() < bar.height()
                assert button.iconSize().width() == 22
    finally:
        window.close()
