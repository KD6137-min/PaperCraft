"""Build the teacher handbook from editable content and verified UI screenshots.

Run: python -m tools.make_teacher_guide
Outputs docs/teacher-guide/teacher-guide.docx and teacher-guide.md.
No Office dependency is needed to generate the document.
"""
from __future__ import annotations

import json
from pathlib import Path
import struct
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1] / 'docs' / 'teacher-guide'
NS = {
    'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
    'wp': 'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing',
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'pic': 'http://schemas.openxmlformats.org/drawingml/2006/picture',
}
for key, uri in NS.items():
    ET.register_namespace(key, uri)
REL = 'http://schemas.openxmlformats.org/package/2006/relationships'
CT = 'http://schemas.openxmlformats.org/package/2006/content-types'


def tag(name):
    prefix, local = name.split(':')
    return f'{{{NS[prefix]}}}{local}'


def node(parent, qualified_name, **attrs):
    return ET.SubElement(parent, tag(qualified_name), {tag(k) if ':' in k else k: str(v) for k, v in attrs.items()})


def xml(root):
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def mm(value):
    return round(value * 1440 / 25.4)


def run(parent, text, *, bold=False):
    item = node(parent, 'w:r')
    if bold:
        node(node(item, 'w:rPr'), 'w:b')
    for i, line in enumerate(text.split('\n')):
        if i:
            node(item, 'w:br')
        t = node(item, 'w:t')
        t.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
        t.text = line
    return item


def para(parent, text='', style='Body', *, page_break=False, center=False):
    p = node(parent, 'w:p')
    props = node(p, 'w:pPr')
    node(props, 'w:pStyle', **{'w:val': style})
    if page_break:
        node(props, 'w:pageBreakBefore')
    if center:
        node(props, 'w:jc', **{'w:val': 'center'})
    run(p, text)
    return p


def styles():
    root = ET.Element(tag('w:styles'))
    definitions = [
        ('Body', '正文', 20, '243E39', False, 0, 100, 300),
        ('Title', '书名', 64, '174E43', True, 100, 140, 820),
        ('Subtitle', '副标题', 42, '174E43', True, 0, 160, 560),
        ('Heading1', '标题 1', 38, '174E43', True, 0, 180, 500),
        ('Heading2', '标题 2', 25, '246B58', True, 130, 70, 340),
        ('Lead', '导语', 23, '4A7466', False, 0, 150, 340),
        ('Note', '提示', 18, '647B72', False, 50, 90, 270),
        ('Caption', '图注', 17, '647B72', False, 30, 100, 250),
        ('TableText', '表格正文', 19, '243E39', False, 0, 30, 280),
        ('Small', '页眉页脚', 16, '70857C', False, 0, 0, 220),
    ]
    for sid, name, size, color, bold, before, after, line in definitions:
        style = node(root, 'w:style', **{'w:type': 'paragraph', 'w:styleId': sid})
        if sid == 'Body':
            style.set(tag('w:default'), '1')
        node(style, 'w:name', **{'w:val': name})
        if sid != 'Body':
            node(style, 'w:basedOn', **{'w:val': 'Body'})
        pp = node(style, 'w:pPr')
        if sid in ('Heading1', 'Heading2', 'Title', 'Subtitle'):
            node(pp, 'w:keepNext')
        node(pp, 'w:widowControl')
        node(pp, 'w:spacing', **{'w:before': before, 'w:after': after, 'w:line': line, 'w:lineRule': 'exact'})
        if sid in ('Heading1', 'Heading2'):
            node(pp, 'w:outlineLvl', **{'w:val': '0' if sid == 'Heading1' else '1'})
        rp = node(style, 'w:rPr')
        node(rp, 'w:rFonts', **{'w:ascii': 'Calibri', 'w:hAnsi': 'Calibri', 'w:eastAsia': '微软雅黑'})
        if bold:
            node(rp, 'w:b')
        node(rp, 'w:color', **{'w:val': color})
        node(rp, 'w:sz', **{'w:val': size})
        node(rp, 'w:szCs', **{'w:val': size})
        node(rp, 'w:lang', **{'w:val': 'en-US', 'w:eastAsia': 'zh-CN'})
    return root


def table(parent, headers, rows):
    tbl = node(parent, 'w:tbl')
    pr = node(tbl, 'w:tblPr')
    node(pr, 'w:tblW', **{'w:w': mm(174), 'w:type': 'dxa'})
    borders = node(pr, 'w:tblBorders')
    for edge in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        node(borders, 'w:' + edge, **{'w:val': 'single', 'w:sz': 4, 'w:color': 'DCE7E1'})
    node(pr, 'w:tblLayout', **{'w:type': 'fixed'})
    margins = node(pr, 'w:tblCellMar')
    for edge in ('top', 'left', 'bottom', 'right'):
        node(margins, 'w:' + edge, **{'w:w': 95, 'w:type': 'dxa'})
    grid = node(tbl, 'w:tblGrid')
    for width in (53, 121):
        node(grid, 'w:gridCol', **{'w:w': mm(width)})
    for index, values in enumerate([headers] + rows):
        row = node(tbl, 'w:tr')
        rpr = node(row, 'w:trPr')
        node(rpr, 'w:cantSplit')
        if index == 0:
            node(rpr, 'w:tblHeader')
        for col, value in enumerate(values):
            cell = node(row, 'w:tc')
            cp = node(cell, 'w:tcPr')
            node(cp, 'w:tcW', **{'w:w': mm((53, 121)[col]), 'w:type': 'dxa'})
            node(cp, 'w:shd', **{'w:val': 'clear', 'w:fill': 'E8F2ED' if index == 0 else ('F7FAF8' if index % 2 == 0 else 'FFFFFF')})
            node(cp, 'w:vAlign', **{'w:val': 'center'})
            p = para(cell, value, 'TableText')
            if index == 0:
                for r in p.findall(tag('w:r')):
                    r.insert(0, ET.Element(tag('w:rPr')))
                    node(r[0], 'w:b')
    para(parent, '', 'Caption')


def picture(parent, index, width_mm, filename):
    raw = (ROOT / 'assets' / filename).read_bytes()
    width_px, height_px = struct.unpack('>II', raw[16:24])
    cx, cy = round(width_mm * 36000), round(width_mm * height_px / width_px * 36000)
    p = para(parent, '', center=True)
    p.find(tag('w:pPr')).insert(1, ET.Element(tag('w:keepNext')))
    node(p.find(tag('w:pPr')), 'w:spacing', **{'w:before': 0, 'w:after': 80, 'w:line': 240, 'w:lineRule': 'auto'})
    inline = node(node(node(p, 'w:r'), 'w:drawing'), 'wp:inline', distT=0, distB=0, distL=0, distR=0)
    node(inline, 'wp:extent', cx=cx, cy=cy)
    node(inline, 'wp:docPr', id=index, name=filename)
    graphic = node(inline, 'a:graphic')
    data = node(graphic, 'a:graphicData', uri=NS['pic'])
    pic = node(data, 'pic:pic')
    nv = node(pic, 'pic:nvPicPr')
    node(nv, 'pic:cNvPr', id=index, name=filename)
    node(nv, 'pic:cNvPicPr')
    fill = node(pic, 'pic:blipFill')
    node(fill, 'a:blip', **{'r:embed': f'rIdImage{index}'})
    node(node(fill, 'a:stretch'), 'a:fillRect')
    props = node(pic, 'pic:spPr')
    xf = node(props, 'a:xfrm')
    node(xf, 'a:off', x=0, y=0)
    node(xf, 'a:ext', cx=cx, cy=cy)
    node(node(props, 'a:prstGeom', prst='rect'), 'a:avLst')
    return raw


def main():
    content = json.loads((ROOT / 'content.json').read_text(encoding='utf-8-sig'))
    doc = ET.Element(tag('w:document'))
    body = node(doc, 'w:body')
    relationships = ET.Element(f'{{{REL}}}Relationships')
    for ident, kind, target in [('Styles', 'styles', 'styles.xml'), ('Header', 'header', 'header1.xml'), ('Footer', 'footer', 'footer1.xml')]:
        ET.SubElement(relationships, f'{{{REL}}}Relationship', Id='rId' + ident, Type=NS['r'] + '/' + kind, Target=target)
    images = []
    md = [f'# {content["title"]}｜{content["subtitle"]}', content['version'], '']
    for index, page in enumerate(content['pages']):
        if page.get('cover'):
            para(body, content['version'], 'Note')
            para(body, content['title'], 'Title')
            para(body, content['subtitle'], 'Subtitle')
        else:
            para(body, f'{index:02d}  {page["title"]}', 'Heading1', page_break=True)
        md.extend([f'\n## {page["title"]}', ''])
        for block in page['blocks']:
            kind = block['type']
            if kind == 'image':
                image_index = len(images) + 1
                images.append((block['file'], picture(body, image_index, block['width'], block['file'])))
                ET.SubElement(relationships, f'{{{REL}}}Relationship', Id=f'rIdImage{image_index}', Type=NS['r'] + '/image', Target=f'media/{block["file"]}')
                para(body, block['caption'], 'Caption', center=True)
                md.append(f'![{block["caption"]}](assets/{block["file"]})\n')
            elif kind == 'table':
                table(body, block['headers'], block['rows'])
                md.extend(['| ' + ' | '.join(block['headers']) + ' |', '| --- | --- |'] + ['| ' + ' | '.join(row) + ' |' for row in block['rows']] + [''])
            elif kind == 'qa':
                p = para(body, '', 'Body')
                run(p, block['question'] + '\n', bold=True)
                run(p, block['answer'])
                md.extend([f'**{block["question"]}**  ', block['answer'], ''])
            else:
                style = {'h2': 'Heading2', 'lead': 'Lead', 'note': 'Note'}.get(kind, 'Body')
                p = para(body, block['text'], style)
                if kind == 'callout':
                    pr = p.find(tag('w:pPr'))
                    node(pr, 'w:shd', **{'w:val': 'clear', 'w:fill': 'EDF5F0'})
                md.extend([('### ' if kind == 'h2' else '> ' if kind == 'callout' else '') + block['text'], ''])
    section = node(body, 'w:sectPr')
    node(section, 'w:headerReference', **{'w:type': 'default', 'r:id': 'rIdHeader'})
    node(section, 'w:footerReference', **{'w:type': 'default', 'r:id': 'rIdFooter'})
    node(section, 'w:pgSz', **{'w:w': mm(210), 'w:h': mm(297)})
    node(section, 'w:pgMar', **{'w:top': mm(17), 'w:bottom': mm(17), 'w:left': mm(18), 'w:right': mm(18), 'w:header': mm(8), 'w:footer': mm(8), 'w:gutter': 0})
    header = ET.Element(tag('w:hdr'))
    para(header, '在线试卷生成器  /  教师使用手册', 'Small')
    footer = ET.Element(tag('w:ftr'))
    p = para(footer, '网页版 · 2026年12月修订版    |    ', 'Small', center=True)
    field = node(p, 'w:fldSimple', **{'w:instr': 'PAGE'})
    run(field, '1')
    ct = ET.Element(f'{{{CT}}}Types')
    for ext, mime in [('rels', 'application/vnd.openxmlformats-package.relationships+xml'), ('xml', 'application/xml'), ('png', 'image/png')]:
        ET.SubElement(ct, f'{{{CT}}}Default', Extension=ext, ContentType=mime)
    for name, kind in [('document', 'document.main'), ('styles', 'styles'), ('header1', 'header'), ('footer1', 'footer')]:
        ET.SubElement(ct, f'{{{CT}}}Override', PartName=f'/word/{name}.xml', ContentType=f'application/vnd.openxmlformats-officedocument.wordprocessingml.{kind}+xml')
    root_rels = ET.Element(f'{{{REL}}}Relationships')
    ET.SubElement(root_rels, f'{{{REL}}}Relationship', Id='rIdDocument', Type=NS['r'] + '/officeDocument', Target='word/document.xml')
    target = ROOT / 'teacher-guide.docx'
    with ZipFile(target, 'w', ZIP_DEFLATED) as z:
        for name, element in [('word/document.xml', doc), ('word/styles.xml', styles()), ('word/header1.xml', header), ('word/footer1.xml', footer), ('word/_rels/document.xml.rels', relationships), ('_rels/.rels', root_rels), ('[Content_Types].xml', ct)]:
            z.writestr(name, xml(element))
        for name, raw in images:
            z.writestr('word/media/' + name, raw)
    (ROOT / 'teacher-guide.md').write_text('\n'.join(md), encoding='utf-8')
    print(target)


if __name__ == '__main__':
    main()
