"""Add one isolated route to the inspected gateway, with validation and rollback.

Run on the cloud host; does not recreate containers or alter other locations.
"""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import re
import shutil
import subprocess


def patch_config(original, zones, location):
    for marker, text in [("ZONES", zones), ("LOCATION", location)]:
        pattern = rf"(?m)^[ \t]*# BEGIN PAPERCRAFT CLOUD {marker}\n.*?^[ \t]*# END PAPERCRAFT CLOUD {marker}\n?"
        if f"# BEGIN PAPERCRAFT CLOUD {marker}" in original:
            original, count = re.subn(pattern, lambda match: text, original, flags=re.S)
            if count != 1:
                raise ValueError("Unexpected cloud block; refusing to edit")
        elif marker == "ZONES":
            original = zones + "\n" + original
        else:
            anchor = "    location = /developer { return 404; }"
            if original.count(anchor) != 1 or "resolver 127.0.0.11" not in original:
                raise ValueError("Gateway layout differs from the inspected configuration")
            original = original.replace(anchor, location + "\n" + anchor, 1)
    return original


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--container", required=True)
    parser.add_argument("--backups", required=True, type=Path)
    args = parser.parse_args()
    original = args.config.read_bytes()
    folder = Path(__file__).resolve().parent
    candidate = patch_config(original.decode("utf-8"),
                             (folder / "nginx-cloud-zones.conf").read_text(),
                             (folder / "nginx-cloud-location.conf").read_text()).encode("utf-8")
    if candidate == original:
        print("Cloud route already matches; no changes")
        return
    args.backups.mkdir(parents=True, exist_ok=True)
    backup = args.backups / ("nginx-before-papercraft-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".conf")
    shutil.copy2(args.config, backup)
    print("Gateway backup:", backup, flush=True)
    # Preserve the inode: this file is bind-mounted into the existing container.
    try:
        args.config.write_bytes(candidate)
        subprocess.run(["docker", "exec", args.container, "nginx", "-t"], check=True)
        subprocess.run(["docker", "exec", args.container, "nginx", "-s", "reload"], check=True)
    except BaseException:
        args.config.write_bytes(original)
        subprocess.run(["docker", "exec", args.container, "nginx", "-t"], check=True)
        subprocess.run(["docker", "exec", args.container, "nginx", "-s", "reload"], check=True)
        raise
    print("Only /answer-card/ added; gateway reloaded without container restart")


if __name__ == "__main__":
    main()
