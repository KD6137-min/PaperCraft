"""Multi-blank layout, scoring, persistence and unchanged whole-question QR contract."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess

import fitz
import pytest

from web.model import WebProject
from web.server import render_project, export_project_pdf, parse_project
from web.layout import build_layout
from web.fill import minimum_height
from web.cut_qr import encode_layout, decode_manifest


def sample():
    return render_project(WebProject.default().to_dict())


def blocks(result):
    return {b['question_id']: b for p in result['pages'] for b in p['layout']['subjective_blocks']}


def edit(result, operation, **kwargs):
    script = '''import fs from 'node:fs';
import {addBlank,removeBlank,toggleBlankBreak,setFillTotal,setBlankScore,resizeBlank,fillBoundaryChange,applyFillBoundary} from './web/static/fill-editor.js';
import {swapQuestion} from './web/static/editor-core.js';
const {project,pages,operation,id,blank,value}=JSON.parse(fs.readFileSync(0,'utf8'));
const q=project.subjective_questions.find(q=>q.id===id), blocks=new Map(pages.flatMap(p=>p.layout.subjective_blocks).map(b=>[b.question_id,b]));
if(operation==='add')addBlank(q,blank);
if(operation==='remove')removeBlank(q,blank);
if(operation==='break')toggleBlankBreak(q,blank,blocks.get(id).question_rect.w);
if(operation==='total')setFillTotal(q,value);
if(operation==='score')setBlankScore(q,blank,value);
if(operation==='width')resizeBlank(q,blocks.get(id).fill_slots,blank,'right',value);
if(operation==='height'){const c=fillBoundaryChange(project,blocks,id,value);applyFillBoundary(project,blocks,c);}
if(operation==='swap')swapQuestion(project,blocks,id,value);
process.stdout.write(JSON.stringify(project));'''
    payload = dict(project=result['project'], pages=result['pages'], operation=operation, **kwargs)
    run = subprocess.run(['node','--input-type=module','-e',script],input=json.dumps(payload),capture_output=True,text=True,encoding='utf-8',check=True)
    return render_project(json.loads(run.stdout))


def test_legacy_one_blank_and_multi_blank_geometry_and_scores(qapp):
    r=sample();q=r['project']['subjective_questions'][0];qid=q['id']
    assert q['fill_blanks'][0]['score']==2
    r=edit(r,'total',id=qid,value=5)
    for bid in ('b','c'):r=edit(r,'add',id=qid,blank=bid)
    q=r['project']['subjective_questions'][0]
    assert [b['score'] for b in q['fill_blanks']]==[2,2,1]
    slots=blocks(r)[qid]['fill_slots'];assert len(slots)==3
    assert len({s['y'] for s in slots})==1
    assert slots[0]['x']+slots[0]['w']+4==pytest.approx(slots[1]['x'])
    assert slots[0]['w']==pytest.approx(slots[2]['w'])
    r=edit(r,'score',id=qid,blank='c',value=4)
    assert r['project']['subjective_questions'][0]['score']==8
    r=edit(r,'remove',id=qid,blank='b')
    assert [b['score'] for b in r['project']['subjective_questions'][0]['fill_blanks']]==[4,4]


def test_line_break_moves_following_blanks_and_can_be_cancelled(qapp):
    r=sample();qid=r['project']['subjective_questions'][0]['id']
    for bid in ('b','c','d'):r=edit(r,'add',id=qid,blank=bid)
    r=edit(r,'break',id=qid,blank='c');slots=blocks(r)[qid]['fill_slots']
    assert [s['row'] for s in slots]==[0,0,1,1]
    assert slots[2]['y']-slots[0]['y']>=10
    assert slots[0]['rect']['y']+slots[0]['rect']['h']<=slots[2]['rect']['y']
    r=edit(r,'break',id=qid,blank='c');assert {s['row'] for s in blocks(r)[qid]['fill_slots']}=={0}


@pytest.mark.parametrize('added,selected', [('b','b'), ('bcd','b'), ('bcd','c')])
def test_cancel_break_after_manual_resize_rejoins_previous_row(qapp, added, selected):
    r=sample();qid=r['project']['subjective_questions'][0]['id']
    for bid in added:r=edit(r,'add',id=qid,blank=bid)
    r=edit(r,'break',id=qid,blank=selected)
    r=edit(r,'width',id=qid,blank=selected,value=-2)
    before=deepcopy(r['project']['subjective_questions'][0])
    r=edit(r,'break',id=qid,blank=selected)
    slots=blocks(r)[qid]['fill_slots'];index=next(i for i,s in enumerate(slots) if s['id']==selected)
    assert slots[index]['row']==slots[index-1]['row']
    assert {s['row'] for s in slots}=={0}
    after=r['project']['subjective_questions'][0]
    assert [(b['id'],b['score']) for b in after['fill_blanks']]==[(b['id'],b['score']) for b in before['fill_blanks']]
    assert not after['fill_blanks'][index]['break_before']
    reopened=render_project(json.loads(json.dumps(r['project'])))
    assert blocks(reopened)[qid]['fill_slots']==slots


def test_cross_row_separator_is_rendered_in_pdf(qapp):
    r=sample();qid=r['project']['subjective_questions'][0]['id']
    for bid in ('b','c'):r=edit(r,'add',id=qid,blank=bid)
    for bid in ('b','c'):r=edit(r,'break',id=qid,blank=bid)
    slots=blocks(r)[qid]['fill_slots']
    assert [s['row'] for s in slots]==[0,1,2]
    assert [s['separator'] for s in slots]==[True,True,False]
    with fitz.open(stream=export_project_pdf(r['project'],True),filetype='pdf') as pdf:
        page=pdf[blocks(r)[qid]['page_index']-1]
        mm=72/25.4
        for slot in slots:
            area=fitz.Rect((slot['x']+slot['w'])*mm,(slot['y']-6)*mm,
                           (slot['x']+slot['w']+6)*mm,(slot['y']+4)*mm)
            assert ('、' in page.get_text(clip=area))==slot['separator']


def test_manual_width_roundtrip_and_auto_layout_preserve_blank_settings(qapp):
    r=sample();qid=r['project']['subjective_questions'][0]['id']
    r=edit(r,'add',id=qid,blank='b');first=blocks(r)[qid]['fill_slots'][0]
    r=edit(r,'width',id=qid,blank=first['id'],value=-10)
    assert blocks(r)[qid]['fill_slots'][0]['w']==pytest.approx(first['w']-10)
    assert blocks(r)[qid]['fill_slots'][1]['x']==pytest.approx(first['x']+first['w']+4)
    r=edit(r,'break',id=qid,blank='b')
    saved=deepcopy(r['project']['subjective_questions'][0]['fill_blanks'])
    reopened=render_project(json.loads(json.dumps(r['project'])))
    assert reopened['project']['subjective_questions'][0]['fill_blanks']==saved
    reopened['project']['web_tiling']={'version':1,'reset':True}
    reset=render_project(reopened['project'])
    assert reset['project']['subjective_questions'][0]['fill_blanks']==saved


def test_fill_heights_persist_and_travel_with_swapped_question(qapp):
    r=sample();first,second=[q['id'] for q in r['project']['subjective_questions'][:2]]
    original=blocks(r); y=original[second]['question_rect']['y']+4
    r=edit(r,'height',id=second,value=y)
    assert blocks(r)[first]['question_rect']['h']==pytest.approx(original[first]['question_rect']['h']+4)
    assert blocks(r)[second]['question_rect']['h']==pytest.approx(original[second]['question_rect']['h'])
    r=edit(r,'total',id=first,value=9)
    height=blocks(r)[first]['question_rect']['h']
    r=render_project(json.loads(json.dumps(r['project'])))
    assert blocks(r)[first]['question_rect']['h']==pytest.approx(height)
    r=edit(r,'swap',id=first,value=1)
    assert r['project']['subjective_questions'][1]['id']==first
    assert blocks(r)[first]['question_rect']['h']==pytest.approx(height)
    r['project']['web_tiling']={'version':1,'reset':True};r=render_project(r['project'])
    assert r['project']['subjective_questions'][0]['fill_height_mm'] is None
    assert blocks(r)[first]['question_rect']['h']==pytest.approx(blocks(r)[second]['question_rect']['h'])


def test_minimum_height_grows_and_line_addition_borrows_space(qapp):
    r=sample();qid=r['project']['subjective_questions'][0]['id']
    for i in range(1,8):
        r=edit(r,'add',id=qid,blank=f'b{i}');r=edit(r,'break',id=qid,blank=f'b{i}')
    b=blocks(r)[qid];assert b['question_rect']['h']>=84
    assert len({s['row'] for s in b['fill_slots']})==8
    q=parse_project(r['project']).subjective_questions[0]
    assert minimum_height(q,b['question_rect']['w'])==84
    # Exact adjacency: no free strips between questions.
    same=[b for b in blocks(r).values() if b['column_id']=='p1-R']
    for a,b in zip(same,same[1:]):
        gap=b['question_rect']['y']-a['question_rect']['y']-a['question_rect']['h']
        assert gap==pytest.approx(0) or gap==pytest.approx(9)


def test_pdf_and_qr_keep_whole_question_segments(qapp):
    r=sample();qid=r['project']['subjective_questions'][0]['id']
    before=decode_manifest(encode_layout(build_layout(parse_project(r['project']))))
    r=edit(r,'add',id=qid,blank='b')
    layout=build_layout(parse_project(r['project']))
    after=decode_manifest(encode_layout(layout))
    assert len(before['segments'])==len(after['segments'])
    with fitz.open(stream=export_project_pdf(r['project'],True),filetype='pdf') as pdf:
        assert '、' in pdf[0].get_text()
        assert len(pdf)==3


@pytest.mark.parametrize('mutation',[
    lambda q:q.update(fill_blanks=[]),
    lambda q:q['fill_blanks'].append(deepcopy(q['fill_blanks'][0])),
    lambda q:q['fill_blanks'][0].update(score=-1),
    lambda q:q['fill_blanks'][0].update(width_mm=0),
    lambda q:q['fill_blanks'][0].update(break_before=True),
    lambda q:q.update(fill_height_mm=2),
    lambda q:q['fill_blanks'][0].update(score=99),
])
def test_invalid_blank_inputs_rejected(qapp,mutation):
    p=WebProject.default().to_dict();mutation(p['subjective_questions'][0])
    with pytest.raises(ValueError):parse_project(p)


def test_only_fill_terminal_height_drag_preserves_earlier_heights(qapp):
    p=WebProject.default().to_dict();p['subjective_questions']=p['subjective_questions'][:5]
    r=render_project(p); original=blocks(r);last=r['project']['subjective_questions'][-1]['id']
    end=r['project']['web_tiling']['end']['y']
    r=edit(r,'height',id=None,value=end-8)
    assert blocks(r)[last]['question_rect']['h']==pytest.approx(original[last]['question_rect']['h']-8)
    for q in r['project']['subjective_questions'][:-1]:
        assert blocks(r)[q['id']]['question_rect']['h']==pytest.approx(original[q['id']]['question_rect']['h'])


def test_excessive_rows_rejected_without_mutating_saved_project(qapp):
    r=sample();saved=deepcopy(r['project']);candidate=deepcopy(saved)
    q=candidate['subjective_questions'][0]
    q['fill_blanks']=[dict(id=f'b{i}',score=2 if i==0 else 0,width_mm=None,gap_mm=0,break_before=i>0) for i in range(30)]
    with pytest.raises(ValueError,match='空间不足'):
        render_project(candidate)
    assert r['project']==saved


def test_old_fill_image_kept_and_lines_stay_below_image(qapp):
    import base64
    from PySide6.QtCore import QBuffer,QIODevice
    from PySide6.QtGui import QImage
    image=QImage(80,40,QImage.Format_RGB32);image.fill(0xFF227755)
    buffer=QBuffer();buffer.open(QIODevice.WriteOnly);image.save(buffer,'PNG')
    p=WebProject.default().to_dict();q=p['subjective_questions'][0]
    q.pop('fill_blanks');q.pop('fill_height_mm')
    q['stem_image']={'data':base64.b64encode(bytes(buffer.data())).decode(),'mime':'image/png','rect':[12,10,40,20]}
    r=render_project(p);b=blocks(r)[q['id']]
    assert r['project']['subjective_questions'][0]['stem_image']['data']==q['stem_image']['data']
    assert b['fill_slots'][0]['y']>b['stem_image_rect']['y']+b['stem_image_rect']['h']
    with fitz.open(stream=export_project_pdf(r['project'],True),filetype='pdf') as pdf:
        assert pdf[0].get_images()
@pytest.mark.parametrize('delta', [0.123456789, 12.123456789, 12.063829787])
def test_first_nonfill_top_drag_accepts_fractional_screen_coordinates(qapp, delta):
    r=sample();qid=r['project']['subjective_questions'][5]['id']
    old=blocks(r)[qid]['question_rect']['y']
    start=r['project']['web_tiling']['starts'][qid]['y']
    r=edit(r,'height',id=qid,value=start+delta)
    assert blocks(r)[qid]['question_rect']['y']==pytest.approx(old+delta,abs=.00001)
    r=edit(r,'height',id=qid,value=start)
    assert blocks(r)[qid]['question_rect']['y']==pytest.approx(old,abs=.00001)


@pytest.mark.parametrize('overlap,expected', [(0.000001,False), (0.1,True)])
def test_section_heading_overlap_tolerates_only_rounding_noise(qapp, overlap, expected):
    from dataclasses import replace
    from app.layout.validation import validate_layout
    layout=build_layout(parse_project(sample()['project']))
    page=layout.pages[0]
    previous=next(b for b in reversed(page.subjective_blocks) if b.kind=='fill')
    heading=next(h for h in page.section_headers if h.major_index==3)
    # Move just the heading onto the previous fill block's bottom edge.
    heading.rect=replace(heading.rect,y=previous.rect.bottom-overlap)
    validate_layout(layout)
    assert any(i.code=='section_header_overlap' for i in layout.issues)==expected
