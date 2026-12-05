"""Build a deployable archive from an explicit runtime file allowlist."""
from __future__ import annotations

import hashlib
import tarfile
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    target = root / "build" / "jypaper-web.tar.gz"
    target.parent.mkdir(parents=True, exist_ok=True)
    names = ["requirements.txt", "Dockerfile", ".dockerignore", "compose.yaml", "docs/web_deployment.md", "docs/云端部署.md", "docs/desktop_sync_backlog.md", "docs/qr_protocol.md"]
    paths = [root / name for name in names]
    for folder in ("app", "web", "deploy"):
        paths.extend(p for p in (root / folder).rglob("*")
                     if p.is_file() and "__pycache__" not in p.parts and p.suffix not in {".pyc", ".pem", ".key", ".dpapi", ".pfx", ".p12"} and ".env" not in p.name)
    with tarfile.open(target, "w:gz") as archive:
        for path in sorted(paths):
            archive.add(path, arcname=path.relative_to(root).as_posix(), recursive=False)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix(target.suffix + ".sha256").write_text(f"{digest}  {target.name}\n", encoding="ascii")
    print(f"{target} ({target.stat().st_size / 1024 / 1024:.1f} MB)")
    print(f"SHA256 {digest}")


if __name__ == "__main__":
    main()
