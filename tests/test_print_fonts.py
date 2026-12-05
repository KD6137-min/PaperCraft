"""Print-font discovery and real offscreen PDF/SVG regression checks."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from app.render import fonts


def test_windows_print_fonts_include_system_and_user_files(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("WINDIR", str(tmp_path / "Windows"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "User"))
    monkeypatch.delenv("JYPAPER_FONT_DIR", raising=False)
    system = tmp_path / "Windows" / "Fonts"
    user = tmp_path / "User" / "Microsoft" / "Windows" / "Fonts"
    system.mkdir(parents=True)
    user.mkdir(parents=True)
    expected = [system / "simsun.ttc", system / "simhei.ttf", user / "times.ttf", user / "timesbd.ttf"]
    for path in expected:
        path.touch()
    (system / "unrelated.ttf").touch()
    assert fonts.print_font_files() == expected
    monkeypatch.setenv("JYPAPER_FONT_DIR", str(system))
    paths = fonts.print_font_files()
    assert len(paths) == len(set(paths))
    assert paths.count(system / "simsun.ttc") == 1


def test_configured_print_fonts_work_without_windows(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("JYPAPER_FONT_DIR", str(tmp_path))
    for name in ("song.TTC", "hei.ttf", "latin.otf", "README.txt"):
        (tmp_path / name).touch()
    (tmp_path / "folder.ttf").mkdir()
    assert {path.name for path in fonts.print_font_files()} == {"song.TTC", "hei.ttf", "latin.otf"}


def test_macos_print_fonts_include_installed_user_files(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("JYPAPER_FONT_DIR", raising=False)
    folder = tmp_path / "Library" / "Fonts"
    folder.mkdir(parents=True)
    expected = [folder / "simsun.ttc", folder / "simhei.ttf"]
    for path in expected:
        path.touch()
    assert fonts.print_font_files()[:2] == expected


def test_missing_configured_directory_is_reported(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("JYPAPER_FONT_DIR", str(tmp_path / "missing"))
    assert fonts.print_font_files() == []
    assert "印刷字体目录不存在" in caplog.text


@pytest.mark.parametrize("standard_fonts", [True, False])
def test_registration_is_once_and_keeps_ui_font(monkeypatch, caplog, standard_fonts):
    class Database:
        calls = []
        names = {0: ["Droid Sans Fallback"], 1: list(fonts._PRINT_FAMILIES)}

        @classmethod
        def addApplicationFont(cls, path):
            cls.calls.append(path)
            return 0 if path == "bundled.ttf" else (1 if standard_fonts else -1)

        @classmethod
        def applicationFontFamilies(cls, fid):
            return cls.names[fid]

        @classmethod
        def families(cls):
            return cls.names[0] + (cls.names[1] if standard_fonts else [])

    monkeypatch.setattr(fonts, "QFontDatabase", Database)
    monkeypatch.setattr(fonts, "_FAMILY", None)
    monkeypatch.setattr(fonts, "_REGISTERED", False)
    monkeypatch.setattr(fonts, "font_files", lambda: [Path("bundled.ttf")])
    monkeypatch.setattr(fonts, "print_font_files", lambda: [Path("print.ttf")])
    assert fonts.ensure_fonts() == "Droid Sans Fallback"
    assert fonts.ensure_fonts() == "Droid Sans Fallback"
    assert Database.calls == ["bundled.ttf", "print.ttf"]
    if standard_fonts:
        assert not caplog.records
    else:
        assert "无法加载字体" in caplog.text
        assert "缺少标准印刷字体 SimSun, SimHei, Times New Roman" in caplog.text


def test_real_offscreen_pdf_embeds_standard_fonts_and_preview_uses_same_glyphs():
    # Test a fresh renderer process, not a GUI session that already sees system fonts.
    # If these files exist, failure to register them MUST fail, never skip silently.
    paths = {path.name.lower() for path in fonts.print_font_files()}
    if not {"simsun.ttc", "simhei.ttf", "times.ttf", "timesbd.ttf"} <= paths:
        pytest.skip("Standard print font files are not provisioned on this host")
    script = r'''
import json
import fitz
from PySide6.QtGui import QFontDatabase
from web.server import init_renderer
from web.layout import build_layout
from web.model import WebProject
from web.presentation import web_pdf_bytes, svg_previews
init_renderer()
assert {"SimSun", "SimHei", "Times New Roman"} <= set(QFontDatabase.families())
project = WebProject.default()
project.course_name = "字体验收 ABC 123"
layout = build_layout(project)
with fitz.open(stream=web_pdf_bytes(layout), filetype="pdf") as pdf:
    embedded = {f[3] for page in pdf for f in page.get_fonts()}
    assert {"SimSun", "SimHei", "TimesNewRomanPSMT", "TimesNewRomanPS-BoldMT"} <= embedded, embedded
    assert not any("UMing" in name or "Droid" in name or "Liberation" in name for name in embedded), embedded
    spans = [span for block in pdf[0].get_text("dict")["blocks"] for line in block.get("lines", []) for span in line["spans"]]
    for text, family in [(project.school_name, "SimSun"), ("课程名称", "SimSun"), ("选择题", "SimHei"), ("填空题", "SimHei"), ("简答题", "SimHei")]:
        selected = [span for span in spans if text in span["text"]]
        assert selected and all(span["font"] == family for span in selected), (text, selected)
    assert "字体验收 ABC 123" in pdf[0].get_text()
    expected = [page.get_svg_image(text_as_path=True).encode("utf-8") for page in pdf]
    assert svg_previews(layout) == expected
    print(json.dumps({"pages": len(pdf), "fonts": sorted(embedded)}))
'''
    result = subprocess.run([sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
                            env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONUTF8": "1"},
                            capture_output=True, text=True, encoding="utf-8", timeout=90)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout)["pages"] == 3
