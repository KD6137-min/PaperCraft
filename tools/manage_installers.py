"""Keep one latest installer per platform; retain older verified packages separately."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import re
import shutil

ROOT = Path(__file__).resolve().parents[1] / "安装包"
NAME = re.compile(r"answer-card-(\d+\.\d+\.\d+)-(windows-x64\.exe|macos-arm64\.dmg)\Z")


def digest(path: Path) -> str:
    checksum = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            checksum.update(chunk)
    return checksum.hexdigest()


def collect(source: Path, root: Path = ROOT) -> Path:
    source = Path(source).resolve(strict=True)
    match = NAME.fullmatch(source.name)
    if not source.is_file() or match is None:
        raise ValueError('Only versioned Windows EXE and macOS DMG installers are accepted')
    version, platform = match.groups()
    root = Path(root).resolve()
    if root == source.parent:
        return source
    root.mkdir(parents=True, exist_ok=True)
    history = root / '历史版本'
    history.mkdir(exist_ok=True)
    current = list(root.glob('answer-card-*-' + platform))
    if len(current) > 1:
        raise ValueError('More than one latest installer for this platform')
    source_hash = digest(source)
    if current:
        old = current[0]
        old_match = NAME.fullmatch(old.name)
        if old_match is None:
            raise ValueError('Invalid latest installer name')
        old_version = old_match.group(1)
        if old_version == version:
            if digest(old) != source_hash:
                raise ValueError('Same-version installer has different bytes; bump the version first')
            return old
        if tuple(map(int, version.split('.'))) < tuple(map(int, old_version.split('.'))):
            target = history / source.name
            if target.exists():
                if digest(target) != source_hash:
                    raise ValueError('Conflicting historical installer')
            else:
                shutil.copy2(source, target)
            return target
    target = root / source.name
    archived = history / current[0].name if current else None
    if archived and archived.exists() and digest(archived) != digest(current[0]):
        raise ValueError('Conflicting historical installer')
    staged = root / (source.name + '.partial')
    if staged.exists():
        raise ValueError('Incomplete staged installer exists; investigate before replacing')
    shutil.copy2(source, staged)
    if digest(staged) != source_hash:
        raise ValueError('Installer copy failed verification')
    if archived and not archived.exists():
        current[0].replace(archived)
    elif archived:
        current[0].unlink()  # An identical copy is already retained in history.
    staged.replace(target)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packages', type=Path, nargs='+')
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args()
    for path in args.packages:
        print(collect(path, args.root))


if __name__ == '__main__':
    main()
