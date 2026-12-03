"""Update teacher PPT naming and screenshots without rebuilding user-edited slides."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
from xml.dom import minidom
from zipfile import ZipFile

DRAWING_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'
TEXT_UPDATES = {
    '供学生填写答案\n不编题，也不包含题目': '只生成空白答题卡\n不生成试题，不包含题目',
    '先分清：这是答题卡，不是试题卷': '供学生作答的空白答题卡生成器',
    '供学生填写答案': '只生成空白答题卡',
    '不编题，也不包含题目': '不生成试题，不包含题目',
    '试卷预览区': '答题卡预览区',
    '下次用“打开项目”继续编辑试卷': '下次用“打开项目”继续编辑',
    '在线试卷设计': '答题卡生成器',
    '在线试卷生成器': '答题卡生成器',
    '试卷生成器': '答题卡生成器',
}


def update_xml(raw: bytes) -> tuple[bytes, int]:
    document = minidom.parseString(raw)
    changes = 0
    for paragraph in document.getElementsByTagNameNS(DRAWING_NS, 'p'):
        nodes = list(paragraph.getElementsByTagNameNS(DRAWING_NS, 't'))
        text = ''.join(''.join(child.data for child in node.childNodes
                              if child.nodeType == child.TEXT_NODE) for node in nodes)
        replacement = TEXT_UPDATES.get(text)
        if replacement is None or not nodes:
            continue
        # Preserve shape geometry, paragraph/run styling, notes, arrows and other edits.
        for index, node in enumerate(nodes):
            for child in list(node.childNodes):
                node.removeChild(child)
            node.appendChild(document.createTextNode(replacement if index == 0 else ''))
        changes += 1
    return (document.toxml(encoding='utf-8'), changes) if changes else (raw, 0)


def update(source: Path, target: Path, old_assets: Path, new_assets: Path) -> tuple[int, int]:
    if target.exists():
        raise FileExistsError(f'Refusing to overwrite {target}')
    images = {hashlib.sha256(p.read_bytes()).digest(): new_assets/p.name
              for p in old_assets.glob('*.png') if (new_assets/p.name).is_file()}
    texts = pictures = 0
    with ZipFile(source) as original, ZipFile(target, 'x') as output:
        assert original.testzip() is None
        for item in original.infolist():
            data = original.read(item.filename)
            if item.filename.endswith('.xml'):
                data, count = update_xml(data)
                texts += count
            elif item.filename.startswith('ppt/media/') and not item.is_dir():
                replacement = images.get(hashlib.sha256(data).digest())
                if replacement is not None:
                    data = replacement.read_bytes()
                    pictures += 1
            output.writestr(item, data)
    return texts, pictures


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('target', type=Path)
    parser.add_argument('--old-assets', type=Path, required=True)
    parser.add_argument('--new-assets', type=Path, required=True)
    args = parser.parse_args()
    texts, pictures = update(args.source, args.target, args.old_assets, args.new_assets)
    print(f'Updated {texts} text paragraphs and {pictures} embedded screenshots: {args.target}')
