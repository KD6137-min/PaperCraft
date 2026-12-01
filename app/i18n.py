"""加载 Qt 自带中文翻译，使标准按钮/对话框显示中文。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator


def install_translations(app) -> None:
    QLocale.setDefault(QLocale(QLocale.Chinese, QLocale.China))
    candidates: list[Path] = []
    system_dir = Path(QLibraryInfo.path(QLibraryInfo.TranslationsPath))
    candidates.extend([system_dir / "qtbase_zh_CN.qm", system_dir / "qt_zh_CN.qm"])
    local = Path(__file__).resolve().parent / "resources" / "translations"
    candidates.extend([local / "qtbase_zh_CN.qm", local / "qt_zh_CN.qm"])
    translator = QTranslator(app)
    for candidate in candidates:
        if candidate.exists() and translator.load(str(candidate)):
            app.installTranslator(translator)
            app._jypaper_translator = translator  # 防止被回收
            break
