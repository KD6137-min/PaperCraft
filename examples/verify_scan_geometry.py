#!/usr/bin/env python3
"""模拟扫描并验证 PDF/坐标清单的定位协议。

用法：
  python examples/verify_scan_geometry.py 导出的.pdf 导出的.layout.json \
      --rotate 2 --scale 1.02 --perspective 0.01 --crop 2 --overlay out.png
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.scan_geometry import verify_scan  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="简阅扫描几何验证")
    parser.add_argument("pdf")
    parser.add_argument("manifest")
    parser.add_argument("--page", type=int, default=1)
    parser.add_argument("--dpi", type=int, default=300)
    parser.add_argument("--tolerance", type=float, default=0.6)
    parser.add_argument("--rotate", type=float, default=2.0)
    parser.add_argument("--scale", type=float, default=1.02)
    parser.add_argument("--perspective", type=float, default=0.01)
    parser.add_argument("--crop", type=float, default=2.0)
    parser.add_argument("--no-transform", action="store_true")
    parser.add_argument("--remove-marker", default=None)
    parser.add_argument("--overlay", default=None)
    args = parser.parse_args()
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    report = verify_scan(
        args.pdf, manifest, page_index=args.page, dpi=args.dpi,
        tolerance_mm=args.tolerance, apply_transform=not args.no_transform,
        angle_deg=args.rotate, scale=args.scale, perspective=args.perspective,
        crop_mm=args.crop, remove_marker_id=args.remove_marker,
        overlay_path=args.overlay,
    )
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
