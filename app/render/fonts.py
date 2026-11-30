"""可分发中文字体加载：优先使用随应用打包的 Noto Sans CJK SC。"""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtGui import QFontDatabase

_FAMILY: str | None = None
_REGISTERED = False


def resources_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "resources"


def font_files() -> list[Path]:
    base = resources_dir() / "fonts"
    return sorted(base.glob("NotoSansCJK-*.ttc"))


def ensure_fonts() -> str:
    """注册内置字体并返回可用的中文字体族名。"""
    global _FAMILY, _REGISTERED
    if _FAMILY:
        return _FAMILY
    families: list[str] = []
    if not _REGISTERED:
        for path in font_files():
            if not path.exists():
                continue
            fid = QFontDatabase.addApplicationFont(os.fspath(path))
            if fid >= 0:
                families.extend(QFontDatabase.applicationFontFamilies(fid))
        _REGISTERED = True
    preferred = None
    for name in families:
        if "SC" in name:
            preferred = name
            break
    if preferred is None and families:
        preferred = families[0]
    if preferred is None:
        # 环境中没有内置字体时退回到系统中文字体
        for name in ("Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Micro Hei",
                     "Droid Sans Fallback", "Microsoft YaHei"):
            if name in QFontDatabase.families():
                preferred = name
                break
    _FAMILY = preferred or "Sans Serif"
    return _FAMILY
