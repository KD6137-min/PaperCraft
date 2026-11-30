"""可分发中文字体加载：优先使用随应用打包的 Noto Sans CJK SC。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtGui import QFontDatabase

_FAMILY: str | None = None
_FAMILIES: list[str] | None = None
_REGISTERED = False


def resources_dir() -> Path:
    local = Path(__file__).resolve().parent.parent / "resources"
    candidates = [local]
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        candidates.extend([Path(bundle) / "app" / "resources", Path(bundle) / "resources"])
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return local


def font_files() -> list[Path]:
    base = resources_dir() / "fonts"
    return sorted(list(base.glob("*.ttf")) + list(base.glob("*.ttc")) + list(base.glob("*.otf")))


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
    # Droid Sans Fallback：Qt 生成的 ToUnicode 文本层正确（Noto CJK 会把部分汉字
    # 映射为兼容部首，复制/检索异常），作为随包分发的默认字体。
    for name in ("Droid Sans Fallback",):
        if name in families:
            preferred = name
            break
    if preferred is None:
        for name in families:
            if "SC" in name:
                preferred = name
                break
    if preferred is None and families:
        preferred = families[0]
    if preferred is None:
        for name in ("Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Micro Hei",
                     "Droid Sans Fallback", "Microsoft YaHei"):
            if name in QFontDatabase.families():
                preferred = name
                break
    _FAMILY = preferred or "Sans Serif"
    return _FAMILY


def ensure_font_families() -> list[str]:
    """返回显式回退链：中文用 Droid Sans Fallback，拉丁/数字用 DejaVu Sans。

    DroidSansFallbackFull 只含 CJK 字形；若不指定拉丁回退，Qt 会按系统字体
    选择数字字体，导致不同 Windows 环境字形/文本层不一致。
    """
    global _FAMILIES
    if _FAMILIES:
        return _FAMILIES
    primary = ensure_fonts()
    available = set(QFontDatabase.families())
    chain = [primary]
    for name in ("DejaVu Sans", "Liberation Sans", "Noto Sans", "Arial", "Segoe UI"):
        if name in available and name not in chain:
            chain.append(name)
            break
    _FAMILIES = chain
    return _FAMILIES
