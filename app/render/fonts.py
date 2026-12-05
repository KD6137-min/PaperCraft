"""注册印刷用宋体、黑体和 Times New Roman，保留随包字体作为缺字回退。"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from PySide6.QtGui import QFontDatabase

_FAMILY: str | None = None
_REGISTERED = False
_LOG = logging.getLogger(__name__)
_PRINT_FONT_NAMES = ("simsun.ttc", "simhei.ttf", "times.ttf", "timesbd.ttf",
                     "timesi.ttf", "timesbi.ttf")
_PRINT_FAMILIES = ("SimSun", "SimHei", "Times New Roman")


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


def print_font_files() -> list[Path]:
    """Locate host print fonts explicitly: offscreen Qt may not discover them.

    Do not copy system fonts into the application bundle. On macOS, load
    installed user/system print fonts explicitly so spawned renderers see them.
    Other non-Windows servers can supply JYPAPER_FONT_DIR.
    """
    paths: list[Path] = []
    if sys.platform == "win32":
        windows = Path(os.environ.get("WINDIR") or os.environ.get("SystemRoot") or "C:/Windows")
        folders = [windows / "Fonts"]
        local = os.environ.get("LOCALAPPDATA")
        if local:
            folders.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
        paths.extend(folder / name for folder in folders for name in _PRINT_FONT_NAMES
                     if (folder / name).is_file())
    elif sys.platform == "darwin":
        folders = [Path.home() / "Library" / "Fonts", Path("/Library/Fonts")]
        paths.extend(folder / name for folder in folders for name in _PRINT_FONT_NAMES
                     if (folder / name).is_file())
    configured = os.environ.get("JYPAPER_FONT_DIR")
    if configured:
        folder = Path(configured).expanduser()
        if folder.is_dir():
            paths.extend(sorted(path for path in folder.iterdir()
                                if path.is_file() and path.suffix.lower() in {".ttf", ".ttc", ".otf"}))
        else:
            _LOG.warning("印刷字体目录不存在：%s", folder)
    # Avoid registering the same file twice if configuration names a system folder.
    return list(dict.fromkeys(path.resolve() for path in paths))


def _register_font_files(paths: list[Path]) -> list[str]:
    families: list[str] = []
    for path in paths:
        fid = QFontDatabase.addApplicationFont(os.fspath(path))
        if fid >= 0:
            families.extend(QFontDatabase.applicationFontFamilies(fid))
        else:
            _LOG.warning("无法加载字体：%s", path)
    return families


def ensure_fonts() -> str:
    """注册内置与宿主印刷字体；返回界面字体，不改变印刷字体优先级。"""
    global _FAMILY, _REGISTERED
    if _FAMILY:
        return _FAMILY
    families: list[str] = []
    if not _REGISTERED:
        # Keep bundled families separate so loading print fonts does not change UI fonts.
        families = _register_font_files(font_files())
        _register_font_files(print_font_files())
        _REGISTERED = True
        available = set(QFontDatabase.families())
        missing = [name for name in _PRINT_FAMILIES if name not in available]
        if missing:
            _LOG.warning("缺少标准印刷字体 %s；对应文字将使用替代字体。"
                         "请安装字体或配置 JYPAPER_FONT_DIR 后重启服务。", ", ".join(missing))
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

    Windows 和 macOS 使用已安装的 SimSun；缺失时回退到随包的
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
