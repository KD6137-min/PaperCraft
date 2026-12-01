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


def body_families() -> list[str]:
    """模板正文字体链：Times New Roman + 宋体（SimSun）。

    Windows 使用系统 Times New Roman / SimSun；其他平台回退到随包的
    Liberation Serif（Times 度量兼容）与 AR PL UMing（宋体风格）。
    """
    return [
        "Times New Roman", "Liberation Serif",
        "SimSun", "宋体", "AR PL UMing CN", "Noto Serif CJK SC", "DejaVu Serif",
    ]


def heading_families() -> list[str]:
    """模板标题/大题题头：Times New Roman + 黑体（SimHei）。"""
    return [
        "Times New Roman", "Liberation Serif",
        "SimHei", "黑体", "Droid Sans Fallback", "Noto Sans CJK SC",
    ]


def ui_families() -> list[str]:
    """界面字体：不印刷，保持无衬线易读。"""
    primary = ensure_fonts()
    available = set(QFontDatabase.families())
    chain = [primary]
    for name in ("DejaVu Sans", "Liberation Sans", "Noto Sans", "Arial", "Segoe UI"):
        if name in available and name not in chain:
            chain.append(name)
            break
    return chain


def ensure_font_families() -> list[str]:
    # 兼容旧调用：默认正文
    return body_families()
