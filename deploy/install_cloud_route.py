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


def release_location(location, backend=None, static=False):
    if backend is not None:
        if not re.fullmatch(r"papercraft-[a-z0-9-]+:8080", backend):
            raise ValueError("只允许独立的答题卡后端")
        location = location.replace('set $papercraft_backend papercraft-api:8080;',
                                    'set $papercraft_backend '+backend+';')
    if static:
        extra = """
    # Versioned assets stay available to already-open editors.
    location ^~ /answer-card/assets/ {
        alias /srv/downloads/papercraft-web/assets/;
        add_header Cache-Control "public, max-age=31536000, immutable";
        add_header X-Content-Type-Options nosniff always;
    }
    # A slash URI must be rewritten before aliasing a file; otherwise the index
    # module appends index.html again (index.htmlindex.html) and returns 500.
    location = /answer-card/ { rewrite ^ /answer-card/index.html last; }
    location = /answer-card/index.html {
        alias /srv/downloads/papercraft-web/index.html;
        default_type text/html;
        add_header Cache-Control "no-cache";
        add_header X-Content-Type-Options nosniff always;
        add_header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'" always;
    }
    location = /answer-card/version.json {
        alias /srv/downloads/papercraft-web/version.json;
        default_type application/json;
        add_header Cache-Control "no-cache";
        add_header X-Content-Type-Options nosniff always;
    }
"""
        location = location.replace('    # END PAPERCRAFT CLOUD LOCATION',extra+'    # END PAPERCRAFT CLOUD LOCATION')
    return location


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--container", required=True)
    parser.add_argument("--backups", required=True, type=Path)
    parser.add_argument("--backend")
    parser.add_argument("--static", action="store_true")
    args = parser.parse_args()
    original = args.config.read_bytes()
    folder = Path(__file__).resolve().parent
    candidate = patch_config(original.decode("utf-8"),
                             (folder / "nginx-cloud-zones.conf").read_text(),
                             release_location((folder / "nginx-cloud-location.conf").read_text(), args.backend, args.static)).encode("utf-8")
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
