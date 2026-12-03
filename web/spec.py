"""Web edition layout constants; keep printed bubble dimensions unchanged."""
from dataclasses import replace


WEB_SPEC_OVERRIDES = {
    # Calibrated against the visible paper edges of the registrar's two scans.
    # The screenshots do not establish physical paper size, so keep 364 × 257 mm.
    "seal_width_mm": 45.8,
    "outer_margin_mm": 15.2,
    "top_margin_mm": 20.0,
    "bottom_margin_mm": 15.0,
    "header_top_mm": 22.0,
    "header_band_height_mm": 49.0,
    "score_table_height_mm": 22.0,  # Taller heading row for objective question ranges.
    "objective_group_gap_mm": 3.6,
    "objective_slot_width_mm": 6.2,
}

# The scan puts the perforated seal line about 9.6 mm left of the frame.
WEB_SEAL_LINE_INSET_MM = 9.6
WEB_TITLE_Y_MM = 15.0
WEB_FOOTER_Y_FROM_BOTTOM_MM = 10.0
WEB_LEGACY_SPEC_VALUES = {"objective_slot_width_mm": (6.5,)}


def web_paper_spec(spec):
    overrides = dict(WEB_SPEC_OVERRIDES)
    if spec.seal_width_mm != 36.0:
        # Advanced paper settings may deliberately choose another seal width.
        overrides.pop("seal_width_mm")
    return replace(spec, **overrides)
