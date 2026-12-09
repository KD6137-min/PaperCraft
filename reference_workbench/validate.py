"""Validate a generated .jygrade bundle without EasyGrade integration."""
from __future__ import annotations

import argparse
import json

from .bundle import BundleError, validate_bundle


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="校验 PaperCraft .jygrade 参考答案包")
    parser.add_argument("package")
    args = parser.parse_args(argv)
    try:
        manifest = validate_bundle(args.package)
    except (OSError, BundleError) as exc:
        print("INVALID:", exc)
        return 1
    summary = {
        "valid": True,
        "format": manifest["format"],
        "schema_version": manifest["schema_version"],
        "producer": manifest["producer"],
        "paper": manifest["paper"],
        "question_count": len(manifest["questions"]),
        "complete": manifest["validation"]["complete"],
        "warnings": manifest["validation"]["warnings"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
