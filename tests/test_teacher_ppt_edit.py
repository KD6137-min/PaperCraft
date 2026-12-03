from pathlib import Path
from xml.dom import minidom
from zipfile import ZipFile

import pytest

from tools.update_answer_card_ppt import update, update_xml


def test_ppt_product_name_keeps_user_content_and_geometry():
    raw = '''<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:sp><a:xfrm><a:off x="50" y="60"/></a:xfrm><a:p><a:r><a:rPr sz="3400"/><a:t>先分清：这是答题卡，</a:t></a:r><a:r><a:t>不是试题卷</a:t></a:r></a:p><a:p><a:r><a:t>供学生填写答案\n不编题，也不包含题目</a:t></a:r></a:p><a:p><a:r><a:t>可设置该题型数量和分值</a:t></a:r></a:p></p:sp></p:sld>'''.encode('utf-8')
    updated, count = update_xml(raw)
    assert count == 2
    text = updated.decode('utf-8')
    assert '供学生作答的空白答题卡生成器' in text
    assert '不生成试题，不包含题目' in text
    assert '可设置该题型数量和分值' in text
    assert 'x="50" y="60"' in text and 'sz="3400"' in text
    assert update_xml(updated) == (updated, 0)


def test_ppt_replaces_only_recognized_screenshots(tmp_path):
    old = tmp_path/'old'; old.mkdir()
    new = tmp_path/'new'; new.mkdir()
    (old/'overview.png').write_bytes(b'old-screenshot')
    (new/'overview.png').write_bytes(b'new-screenshot')
    source = tmp_path/'source.pptx'; target = tmp_path/'target.pptx'
    with ZipFile(source, 'w') as z:
        z.writestr('ppt/media/image1.png', b'old-screenshot')
        z.writestr('ppt/media/user-image.png', b'user-upload')
        z.writestr('ppt/slides/slide1.xml', b'<root>unchanged</root>')
    assert update(source, target, old, new) == (0, 1)
    with ZipFile(target) as z:
        assert z.read('ppt/media/image1.png') == b'new-screenshot'
        assert z.read('ppt/media/user-image.png') == b'user-upload'
        assert z.read('ppt/slides/slide1.xml') == b'<root>unchanged</root>'
    with ZipFile(source) as z:
        assert z.read('ppt/media/image1.png') == b'old-screenshot'
    with pytest.raises(FileExistsError):
        update(source, target, old, new)
