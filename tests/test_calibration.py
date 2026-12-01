from __future__ import annotations

from pathlib import Path

import fitz
import pytest

from app.export.calibration import export_calibration_pdf
from app.model.units import PT_PER_MM


def test_calibration_page_geometry_and_text(tmp_path: Path, qapp) -> None:
    path = export_calibration_pdf(tmp_path / "校准.pdf")
    doc = fitz.open(path)
    try:
        assert doc.page_count == 1
        page = doc[0]
        assert page.rect.width / PT_PER_MM == pytest.approx(364.0, abs=1e-3)
        assert page.rect.height / PT_PER_MM == pytest.approx(257.0, abs=1e-3)
        text = page.get_text()
        assert "校准" in text
        assert "100 mm" in text
        assert not page.get_images(full=True)
        assert any(("SimSun" in f[3] or "UMing" in f[3] or "LiberationSerif" in f[3]) for f in page.get_fonts(full=True))
    finally:
        doc.close()
