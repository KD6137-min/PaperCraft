from pathlib import Path

import pytest

from tools.manage_installers import collect


def test_collect_keeps_one_latest_and_archives_older_versions(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    root = tmp_path / 'installers'
    old = source / 'answer-card-1.1.1-windows-x64.exe'
    new = source / 'answer-card-1.1.2-windows-x64.exe'
    mac = source / 'answer-card-1.1.2-macos-arm64.dmg'
    old.write_bytes(b'old')
    new.write_bytes(b'new')
    mac.write_bytes(b'mac')
    assert collect(old, root).read_bytes() == b'old'
    assert collect(new, root).read_bytes() == b'new'
    assert (root / '历史版本' / old.name).read_bytes() == b'old'
    assert collect(old, root).read_bytes() == b'old'
    assert collect(mac, root).read_bytes() == b'mac'
    assert collect(new, root).read_bytes() == b'new'
    assert len(list(root.glob('*.exe'))) == 1
    assert len(list(root.glob('*.dmg'))) == 1
    old.write_bytes(b'modified')
    with pytest.raises(ValueError, match='Conflicting'):
        collect(old, root)
    new.write_bytes(b'modified')
    with pytest.raises(ValueError, match='Same-version'):
        collect(new, root)


def test_collect_rejects_non_installers(tmp_path):
    file = tmp_path / 'notes.txt'
    file.write_text('not an installer')
    with pytest.raises(ValueError, match='Only versioned'):
        collect(file, tmp_path / 'installers')
