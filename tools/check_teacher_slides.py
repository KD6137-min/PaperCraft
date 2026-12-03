"""Check the editable eight-slide deck and its matching PDF."""
from pathlib import Path
import json
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile
import fitz

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs/teacher-slides'
NS = {'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
      'p': 'http://schemas.openxmlformats.org/presentationml/2006/main'}
REQUIRED = [
    ('供学生作答的空白答题卡生成器', '不生成试题', '不包含题目', '定位块', '二维码'),
    ('菜单栏', '可上下滚动', '答题卡预览区'),
    ('实时显示', '在菜单栏填写'),
    ('20', '多选', '判断', '垃圾桶'),
    ('5 道填空', '4 道简答', '前 / 后', '选择题型', '自动重排'),
    ('弹出菜单', '上边缘', '下边缘'),
    ('一题一栏', '菜单栏底部', '不足目标', '超出目标', '总分红色', '总分绿色'),
    ('保存项目', '打开项目', '导出 PDF', '打印'),
]


def main():
    pptx = next(OUT.glob('*.pptx'))
    pdf = next(OUT.glob('*.pdf'))
    with ZipFile(pptx) as archive:
        slides = sorted((n for n in archive.namelist() if re.fullmatch(r'ppt/slides/slide\d+\.xml', n)),
                        key=lambda n: int(re.search(r'slide(\d+)', n)[1]))
        assert len(slides) == 8
        image_count = 0
        for name, required in zip(slides, REQUIRED):
            tree = ET.fromstring(archive.read(name))
            text = '\n'.join(t.text or '' for t in tree.findall('.//a:t', NS))
            compact = re.sub(r'\s+', '', text)
            assert all(re.sub(r'\s+', '', word) in compact for word in required), (name, text)
            assert '参考答案' not in text and 'Word' not in text
            images = tree.findall('.//p:pic', NS)
            assert images, name
            image_count += len(images)
            for blip in tree.findall('.//a:blip', NS):
                assert '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed' in blip.attrib
        assert image_count >= 15
    with fitz.open(pdf) as document:
        assert len(document) == 8
        for page, required in zip(document, REQUIRED):
            text = page.get_text()
            # WPS may insert line breaks around Chinese text; spaces are nonessential.
            compact = re.sub(r'\s+', '', text)
            assert all(re.sub(r'\s+', '', word) in compact for word in required), (page.number, text)
            assert abs(page.rect.width/page.rect.height - 16/9) < .001
            for block in page.get_text('dict')['blocks']:
                if block['type'] == 0:
                    assert fitz.Rect(block['bbox']) in page.rect, (page.number, block['bbox'])
    manifest = json.loads((OUT/'assets/manifest.json').read_text(encoding='utf-8-sig'))
    assert len(manifest) == 15
    for item in manifest.values():
        assert (OUT/'assets'/item['file']).is_file()
        for target in item['targets'].values():
            assert min(target.values()) >= 0
            assert target['x'] + target['w'] <= 1.001
            assert target['y'] + target['h'] <= 1.001
    print(f'PASS: 8 editable slides, {image_count} embedded pictures, 8-page PDF, required content, bounds and 15 screenshot assets')


if __name__ == '__main__':
    main()
