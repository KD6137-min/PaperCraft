"""Exercise the real JS boundary commands against Python layout/PDF generation."""
import copy
import json
from pathlib import Path
import shutil
import subprocess

import fitz
import pytest

from web.model import WebProject
from web.server import render_project, export_project_pdf, parse_project
from web.layout import build_layout
from web.cut_qr import decode_manifest, encode_layout

ROOT = Path(__file__).resolve().parents[1]


def edit(result, operation, **kwargs):
    completed = subprocess.run([shutil.which('node'), str(ROOT / 'tests/tiled_operation.mjs')],
        input=json.dumps(dict(project=result['project'], operation=operation, **kwargs)),
        text=True, encoding='utf-8', capture_output=True, check=True, cwd=ROOT)
    return json.loads(completed.stdout)


def blocks(result):
    return {b['question_id']: b for p in result['pages'] for b in p['layout']['subjective_blocks']}


def shorts(result):
    return [q['id'] for q in result['project']['subjective_questions'] if q['kind'] == 'short']


def initial(count=4):
    p = WebProject.default().to_dict()
    p['subjective_questions'] = p['subjective_questions'][:5 + count]
    return render_project(p)


def clean(result):
    assert result['summary']['errors'] == []
    # Every occupied column has adjacent rectangles, allowing section headings.
    for page in result['pages']:
        rows = list(page['layout']['subjective_blocks'])
        for b in blocks(result).values():
            rows += [part for part in b.get('continuations', []) if part['page_index'] == page['layout']['page_index']]
        for col in page['layout']['columns']:
            pieces = sorted((r['question_rect'] for r in rows if r['column_id'] == col['column_id']), key=lambda r: r['y'])
            for a, b in zip(pieces, pieces[1:]):
                gap = b['y'] - a['y'] - a['h']
                assert gap == pytest.approx(0, abs=.001) or gap == pytest.approx(9, abs=.001)


@pytest.mark.parametrize('count,pages', [(1,1),(2,2),(3,2),(4,3)])
def test_default_tiled_workspaces(qapp,count,pages):
    r = initial(count)
    assert r['summary']['page_count'] == pages
    clean(r)
    if count in (2,4):
        assert blocks(r)[shorts(r)[-1]]['continuations'][-1]['column_id'] == f'p{pages}-R'


def test_move_second_right_extends_first_across_page_and_splits_target(qapp):
    r = initial()
    first, second, third, fourth = shorts(r)
    r = render_project(edit(r,'move',id=second,action='right'))
    clean(r)
    b = blocks(r)
    assert b[first]['continuations'][-1]['column_id'] == 'p2-L'
    assert b[second]['column_id'] == b[third]['column_id'] == 'p2-R'
    assert b[second]['question_rect']['h'] == pytest.approx(b[third]['question_rect']['h'])
    assert b[fourth]['page_index'] == 3


def test_previous_page_splits_right_and_removes_stale_tail(qapp):
    r = initial()
    first,second,third,fourth = shorts(r)
    r = render_project(edit(r,'move',id=fourth,action='prev'))
    clean(r)
    assert r['summary']['page_count'] == 2
    b = blocks(r)
    assert b[second]['column_id'] == 'p2-L'
    assert b[third]['question_rect']['h'] == b[fourth]['question_rect']['h'] == 110
    assert not b[fourth].get('continuation')
    saved = copy.deepcopy(r['project'])
    saved['course_name'] = '修改名称不恢复尾巴'
    saved['subjective_questions'][-1]['score'] = 12
    again = render_project(saved)
    assert again['summary']['page_count'] == 2
    assert blocks(again)[fourth]['question_rect'] == b[fourth]['question_rect']


def test_first_short_moved_next_page_equalizes_fill_group(qapp):
    r = initial()
    r = render_project(edit(r,'move',id=shorts(r)[0],action='next'))
    clean(r)
    fill = [b for b in blocks(r).values() if b['kind'] == 'fill']
    assert all(b['question_rect']['h'] == pytest.approx(fill[0]['question_rect']['h']) for b in fill)
    assert fill[-1]['question_rect']['y'] + fill[-1]['question_rect']['h'] == pytest.approx(242)


def test_drag_shared_edge_moves_next_question_into_left_column(qapp):
    r = initial(3)
    _, second, third = shorts(r)
    r = render_project(edit(r,'drag',id=third,column=2,y=160))
    clean(r)
    b = blocks(r)
    assert b[second]['question_rect']['y'] + b[second]['question_rect']['h'] == 160
    assert b[third]['column_id'] == 'p2-L'
    assert b[third]['continuations'][0]['column_id'] == 'p2-R'
    # 9 mm left at the bottom cannot create a question start.
    r = render_project(edit(r,'drag',id=third,column=2,y=233))
    assert blocks(r)[third]['column_id'] == 'p2-R'
    assert blocks(r)[second]['question_rect']['h'] == 220


def test_multiple_continuations_qr_pdf_and_terminal_retraction(qapp):
    r = initial(1)
    last = shorts(r)[-1]
    r = render_project(edit(r,'add-page'))
    r = render_project(edit(r,'add-page'))
    clean(r)
    b = blocks(r)[last]
    assert len(b['continuations']) == 4
    layout = build_layout(parse_project(r['project']))
    manifest = decode_manifest(encode_layout(layout))
    assert [s['part'] for s in manifest['segments'] if s['part'] > 0] == [1,2,3,4]
    with fitz.open(stream=export_project_pdf(r['project'],True),filetype='pdf') as pdf:
        assert sum(p.get_text().count('（续答）') for p in pdf) == 4
        assert all('（续第1题）' not in p.get_text() for p in pdf)
    r = render_project(edit(r,'drag',id=None,column=5,y=23))
    assert r['project']['web_tiling']['end']['side'] == 'L'
    r = render_project(edit(r,'drag',id=None,column=4,y=23))
    assert r['summary']['page_count'] == 2
    r = render_project(r['project'])
    assert r['summary']['page_count'] == 2
    assert len(blocks(r)[last]['continuations']) == 2


def test_adding_question_splits_added_workspace_not_earlier_pages(qapp):
    r = initial(1)
    first = shorts(r)[0]
    original = blocks(r)[first]['question_rect']
    r = render_project(edit(r,'add-page'))
    q = dict(r['project']['subjective_questions'][-1],id='new-short',slot_page=None,slot_column=None)
    r = render_project(edit(r,'insert',id=first,question=q))
    clean(r)
    assert r['summary']['page_count'] == 2
    assert blocks(r)[first]['question_rect'] == original
    assert blocks(r)['new-short']['column_id'] == 'p2-R'
    assert blocks(r)[first]['continuations'][-1]['column_id'] == 'p2-L'


@pytest.mark.parametrize('change', [ {'version':2}, {'version':1,'starts':[]},
    {'version':1,'starts':{'x':{'page':31,'side':'L','y':22}},'end':{}},
    {'version':1,'starts':{'x':{'page':1,'side':'invalid','y':22}},'end':{}} ])
def test_invalid_tiling_is_rejected(qapp,change):
    data=WebProject.default().to_dict()
    data['web_tiling']=change
    with pytest.raises(ValueError):
        parse_project(data)


def test_first_short_can_move_back_and_shrink_fill_group(qapp):
    r=initial()
    first=shorts(r)[0]
    r=render_project(edit(r,'move',id=first,action='next'))
    r=render_project(edit(r,'move',id=first,action='prev'))
    clean(r)
    fill=[b for b in blocks(r).values() if b['kind']=='fill']
    assert max(b['question_rect']['h'] for b in fill)-min(b['question_rect']['h'] for b in fill)<.001
    assert blocks(r)[first]['column_id']=='p1-R'
    assert fill[-1]['question_rect']['y']+fill[-1]['question_rect']['h']==pytest.approx(blocks(r)[first]['question_rect']['y']-9)


def test_inserting_short_inside_fill_group_rebalances_local_column(qapp):
    r=initial()
    first=r['project']['subjective_questions'][0]['id']
    q=dict(r['project']['subjective_questions'][-1],id='inserted-short',slot_page=None,slot_column=None)
    r=render_project(edit(r,'insert',id=first,question=q))
    clean(r)
    assert r['summary']['counts']['subjective_questions']==10
    assert blocks(r)['inserted-short']['column_id']=='p1-R'
    assert blocks(r)['inserted-short']['question_rect']['h']>=37
    r=render_project(edit(r,'delete',id='inserted-short'))
    clean(r)
    assert r['summary']['counts']['subjective_questions']==9


def test_repeated_fill_insertions_reflow_without_column_capacity_error(qapp):
    r = initial()
    for index in range(12):
        fill_id = [q['id'] for q in r['project']['subjective_questions']
                   if q['kind'] == 'fill'][-1]
        question = {
            'id': f'added-fill-{index}', 'kind': 'fill', 'score': 2,
            'height_mm': 14, 'slot_page': None, 'slot_column': None,
        }
        r = render_project(edit(r, 'insert', id=fill_id, question=question))
    clean(r)
    assert r['summary']['errors'] == []
    assert r['summary']['page_count'] >= 3


def test_moving_fill_question_moves_remaining_fill_group_to_next_page(qapp):
    r = initial()
    fills = [q['id'] for q in r['project']['subjective_questions'] if q['kind'] == 'fill']
    r = render_project(edit(r, 'move-fill-page', id=fills[2], action='fill-next-page'))
    clean(r)
    b = blocks(r)
    assert b[fills[0]]['page_index'] == b[fills[1]]['page_index'] == 1
    assert all(b[qid]['page_index'] >= 2 for qid in fills[2:])
    assert r['project']['web_tiling']['fill_breaks'] == [fills[2]]
    r = render_project(edit(r, 'move-fill-page', id=fills[2], action='fill-prev-page'))
    clean(r)
    b = blocks(r)
    assert all(b[qid]['page_index'] == 1 for qid in fills[:3])
    assert all(b[qid]['page_index'] == 2 for qid in fills[3:])
    assert r['project']['web_tiling']['fill_breaks'] == [fills[3]]


def test_fifteen_fills_move_eleventh_back_without_moving_later_fills(qapp):
    r = initial()
    base = copy.deepcopy(r['project']['subjective_questions'][0])
    questions = []
    for number in range(1, 16):
        question = copy.deepcopy(base)
        question['id'] = f'fill-{number}'
        question['height_mm'] = 14
        questions.append(question)
    project = copy.deepcopy(r['project'])
    project['subjective_questions'] = questions
    project['web_tiling'] = {'version': 1, 'reset': True}
    r = render_project(project)
    assert all(blocks(r)[q['id']]['column_id'] == 'p1-R' for q in questions)

    r = render_project(edit(r, 'move-fill-page', id='fill-11', action='fill-next-page'))
    assert all(blocks(r)[f'fill-{n}']['page_index'] == 2 for n in range(11, 16))
    r = render_project(edit(r, 'move-fill-page', id='fill-11', action='fill-prev-page'))
    clean(r)
    assert all(blocks(r)[f'fill-{n}']['column_id'] == 'p1-R' for n in range(1, 12))
    assert all(blocks(r)[f'fill-{n}']['page_index'] == 2 for n in range(12, 16))
    assert r['project']['web_tiling']['fill_breaks'] == ['fill-12']


def test_moved_fifteenth_fill_does_not_stretch_later_page(qapp):
    r = render_project(WebProject.default().to_dict())
    for number in range(6, 20):
        last_fill = [q['id'] for q in r['project']['subjective_questions']
                     if q['kind'] == 'fill'][-1]
        question = {'id': f'fill-{number}', 'kind': 'fill', 'score': 2,
                    'height_mm': 14, 'slot_page': None, 'slot_column': None}
        r = render_project(edit(r, 'insert', id=last_fill, question=question))
    clean(r)
    before = blocks(r)
    assert all(before[f'fill-{n}']['column_id'] == 'p1-R' for n in range(6, 16))
    assert all(before[f'fill-{n}']['column_id'] == 'p2-L' for n in range(16, 20))
    next_subjective = shorts(r)[0]
    assert before[next_subjective]['column_id'] == 'p2-L'

    r = render_project(edit(r, 'move-fill-page', id='fill-15', action='fill-next-page'))
    clean(r)
    after = blocks(r)
    assert all(after[f'fill-{n}']['column_id'] == 'p2-L' for n in range(15, 20))
    assert all(after[f'fill-{n}']['question_rect']['h'] == pytest.approx(14)
               for n in range(15, 20))
    assert after['fill-19']['question_rect']['y'] + after['fill-19']['question_rect']['h'] < 100
    assert after[next_subjective]['column_id'] == 'p2-L'
    assert after[next_subjective]['question_rect']['y'] >= after['fill-19']['question_rect']['y'] + after['fill-19']['question_rect']['h'] + 9
    assert r['project']['web_tiling']['fill_breaks'] == ['fill-15']
    with fitz.open(stream=export_project_pdf(r['project'], True), filetype='pdf') as pdf:
        assert len(pdf) == r['summary']['page_count']

    r = render_project(edit(r, 'move-fill-page', id='fill-15', action='fill-prev-page'))
    clean(r)
    back = blocks(r)
    assert back['fill-15']['column_id'] == 'p1-R'
    assert all(back[f'fill-{n}']['column_id'] == 'p2-L' for n in range(16, 20))
    assert all(back[f'fill-{n}']['question_rect']['h'] == pytest.approx(14)
               for n in range(16, 20))
    assert back[next_subjective]['column_id'] == 'p2-L'


def test_compact_moved_fills_use_next_column_only_after_first_is_full(qapp):
    r = initial()
    base = copy.deepcopy(r['project']['subjective_questions'][0])
    questions = [dict(copy.deepcopy(base), id=f'fill-{n}', height_mm=14)
                 for n in range(1, 19)]
    project = copy.deepcopy(r['project'])
    project['subjective_questions'] = questions
    project['web_tiling'] = {'version': 1, 'reset': True}
    r = render_project(project)
    r = render_project(edit(r, 'move-fill-page', id='fill-3', action='fill-next-page'))
    clean(r)
    moved = [blocks(r)[f'fill-{n}'] for n in range(3, 19)]
    left = [b for b in moved if b['column_id'] == 'p2-L']
    right = [b for b in moved if b['column_id'] == 'p2-R']
    assert len(left) == 15 and len(right) == 1
    assert all(b['question_rect']['h'] == pytest.approx(14) for b in moved)


def test_following_short_uses_second_page_right_when_fills_spill_across_columns(qapp):
    r = initial()
    base = copy.deepcopy(r['project']['subjective_questions'][0])
    questions = [dict(copy.deepcopy(base), id=f'fill-{n}', height_mm=14)
                 for n in range(1, 19)]
    short = copy.deepcopy(next(q for q in r['project']['subjective_questions']
                               if q['kind'] == 'short'))
    short['id'] = 'following-short'
    project = copy.deepcopy(r['project'])
    project['subjective_questions'] = questions + [short]
    project['web_tiling'] = {'version': 1, 'reset': True}
    r = render_project(project)
    r = render_project(edit(r, 'move-fill-page', id='fill-3', action='fill-next-page'))
    clean(r)
    b = blocks(r)
    assert b['fill-18']['column_id'] == 'p2-R'
    assert b['following-short']['column_id'] == 'p2-R'
    assert b['following-short']['question_rect']['y'] >= (
        b['fill-18']['question_rect']['y'] + b['fill-18']['question_rect']['h'] + 9)


def test_fill_group_can_cover_intermediate_page_without_single_fill_monopoly(qapp):
    r=initial(1)
    first=shorts(r)[0]
    r=render_project(edit(r,'move',id=first,action='next'))
    r=render_project(edit(r,'move',id=first,action='next'))
    clean(r)
    fill=[b for b in blocks(r).values() if b['kind']=='fill']
    assert {b['column_id'] for b in fill}=={'p1-R','p2-L','p2-R'}
    assert not any(b.get('continuation') for b in fill)
    assert blocks(r)[first]['page_index']==3


def test_content_minimum_affects_snap_and_rejected_move_keeps_image(qapp):
    from tests.test_web import image_data
    r=initial(3)
    third=shorts(r)[2]
    data=copy.deepcopy(r['project'])
    q=next(q for q in data['subjective_questions'] if q['id']==third)
    q['stem_image']={'data':image_data(),'mime':'image/png','rect':[12,10,60,100]}
    r=render_project(data)
    r=render_project(edit(r,'drag',id=third,column=2,y=170))
    assert blocks(r)[third]['column_id']=='p2-R'
    assert blocks(r)[third]['stem_image_rect']['h']==100
    before=copy.deepcopy(r['project'])
    # Splitting a 220mm column into two 110mm tiles would clip the 114mm minimum.
    with pytest.raises(subprocess.CalledProcessError):
        edit(r,'move',id=third,action='left')
    assert r['project']==before


def assert_complete_ownership(result):
    tile=result['project']['web_tiling']
    first=tile['starts'][result['project']['subjective_questions'][0]['id']]
    def index(p):
        return (p['page']-1)*2+(p['side']=='R')
    for column in range(index(first),index(tile['end'])+1):
        geometry=tile['columns'][column]
        low=first['y'] if column==index(first) else geometry['top']
        high=tile['end']['y'] if column==index(tile['end']) else geometry['bottom']
        if high-low<.001:
            continue
        cid=f'p{column//2+1}-'+('R' if column%2 else 'L')
        intervals=[]
        for page in result['pages']:
            for h in page['layout']['section_headers']:
                if h['column_id']==cid and h['category']=='subjective':
                    intervals.append((h['rect']['y'],h['rect']['y']+9))
        for b in blocks(result).values():
            for part in [b,*b.get('continuations',[])]:
                if part['column_id']==cid:
                    r=part['question_rect'];intervals.append((r['y'],r['y']+r['h']))
        intervals.sort()
        assert intervals and intervals[0][0]==pytest.approx(low,abs=.001),(cid,intervals,low,high)
        for a,b in zip(intervals,intervals[1:]):
            assert a[1]==pytest.approx(b[0],abs=.001),(cid,intervals)
        assert intervals[-1][1]==pytest.approx(high,abs=.001),(cid,intervals,high)


def test_repeated_moves_never_leave_unowned_or_overlapping_space(qapp):
    import random
    rng=random.Random(20261204)
    r=initial()
    for _ in range(45):
        qid=rng.choice(shorts(r))
        try:
            data=edit(r,'move',id=qid,action=rng.choice(['left','right','prev','next']))
            candidate=render_project(data)
        except (ValueError,subprocess.CalledProcessError):
            continue
        clean(candidate)
        assert_complete_ownership(candidate)
        r=candidate


def test_growing_objective_section_rebases_subjective_start_without_overlap(qapp):
    r=initial()
    data=copy.deepcopy(r['project'])
    section=data['objective_sections'][0]
    section['question_ids']=[f'objective-{i}' for i in range(200)]
    r=render_project(data)
    clean(r)
    assert r['summary']['counts']['objective_questions']==200
    assert_complete_ownership(r)


def test_third_question_moved_previous_page_shares_fractional_boundary(qapp):
    r = initial(3)
    data = copy.deepcopy(r['project'])
    ids = shorts(r)
    for section in data['objective_sections']:
        section['question_ids'] = []
    data['subjective_questions'] = [q for q in data['subjective_questions'] if q['kind'] == 'short']
    data['web_tiling']['starts'] = {
        ids[0]: {'page': 1, 'side': 'R', 'y': 22},
        ids[1]: {'page': 1, 'side': 'R', 'y': 128},
        ids[2]: {'page': 2, 'side': 'L', 'y': 22},
    }
    data['web_tiling']['end'] = {'page': 2, 'side': 'R', 'y': 242}
    r = render_project(data)
    r = render_project(edit(r, 'move', id=ids[2], action='prev'))
    for result in (r, render_project(copy.deepcopy(r['project']))):
        clean(result)
        assert result['summary']['page_count'] == 1
        b = blocks(result)
        for above, below in zip(ids, ids[1:]):
            assert b[above]['bottom_boundary_id'] == b[below]['top_boundary_id']
            assert set(b[above]['marker_ids']) & set(b[below]['marker_ids'])
        page = result['pages'][0]['layout']
        boundaries = [x for x in page['boundaries'] if x['column_id'] == 'p1-R']
        assert len(boundaries) == 4  # top + 2 shared edges + bottom
        assert sum(x['shared'] for x in boundaries) == 2
        owners = {x['id'] for x in boundaries}
        assert sum(m['role'] == 'subjective_boundary_anchor' and m['owner_id'] in owners
                   for m in page['markers']) == 8
    from web.presentation import web_pdf_bytes
    from web.pdf_cut_manifest import read_cut_layout
    with fitz.open(stream=web_pdf_bytes(build_layout(parse_project(r['project']))), filetype='pdf') as pdf:
        assert len(pdf) == 1 and read_cut_layout(pdf)
