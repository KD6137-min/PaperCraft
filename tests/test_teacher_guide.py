"""Validate the delivered teacher handbook, including its rendered pagination."""
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import fitz

ROOT = Path(__file__).resolve().parents[1] / 'docs/teacher-guide'
NS = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}


def test_teacher_guide_is_editable_and_images_are_not_line_clipped():
    with ZipFile(ROOT / 'teacher-guide.docx') as archive:
        assert archive.testzip() is None
        root = ET.fromstring(archive.read('word/document.xml'))
        text = ''.join(root.itertext())
        assert '直接在小框中修改分值' in text
        assert '参考答案' not in text and 'Word' not in text
        assert len(root.findall('.//w:drawing', NS)) == 4
        assert len(root.findall('.//w:t', NS)) > 150
        for paragraph in root.findall('.//w:p', NS):
            if paragraph.find('.//w:drawing', NS) is not None:
                spacing = paragraph.find('./w:pPr/w:spacing', NS)
                assert spacing.get('{%s}lineRule' % NS['w']) == 'auto'


def test_teacher_guide_pdf_pages_match_the_contents_and_have_no_overflow():
    content = json.loads((ROOT / 'content.json').read_text(encoding='utf-8-sig'))
    normalize = lambda text: ''.join(text.split())
    with fitz.open(ROOT / 'teacher-guide.pdf') as pdf:
        assert len(pdf) == len(content['pages']) == 10
        for page, section in zip(pdf, content['pages']):
            text = normalize(page.get_text())
            heading = content['title'] if section.get('cover') else section['title']
            assert normalize(heading) in text
            assert normalize(section['blocks'][-1]['text']) in text
            assert '参考答案' not in text and 'Word' not in text
            assert abs(page.rect.width * 25.4 / 72 - 210) < .1
            for block in page.get_text('dict')['blocks']:
                if block['type'] == 0:
                    for line in block['lines']:
                        for span in line['spans']:
                            assert span['bbox'][2] <= page.rect.width
                            assert span['bbox'][3] <= page.rect.height
