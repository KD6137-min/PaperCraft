"""Objective score headers show minor-number ranges in the same two-line cell."""
import fitz
import pytest

from web.model import WebProject
from web.layout import build_layout
from web.server import export_project_pdf


@pytest.mark.parametrize('counts', [(20, 5, 1), (1, 0, 0), (0, 7, 3), (0, 0, 0)])
def test_objective_score_ranges_are_centered_below_major_in_same_cell(qapp, counts):
    project=WebProject.default()
    for kind,count in zip(('single','multi','judge'),counts):
        project.set_objective_count(kind,count)
    layout=build_layout(project)
    table=layout.pages[0].header.score_table_rect
    assert table.h==22
    majors=project.major_sections()
    n=max(6,sum(len(m.question_ids) if m.score_mode=='per_question' else 1 for m in majors))
    column_w=(table.w-30)/n
    header_h=9 if any(counts) else table.h/3
    mm=72/25.4
    with fitz.open(stream=export_project_pdf(project.to_dict(),True),filetype='pdf') as pdf:
        first=pdf[0]
        for i,major in enumerate(m for m in majors if m.category=='objective'):
            left=table.x+15+column_w*i
            area=fitz.Rect(left*mm,table.y*mm,(left+column_w)*mm,(table.y+header_h)*mm)
            expected=f'1-{len(major.question_ids)}'
            assert first.get_text(clip=area).split()==[major.major_label,expected]
            spans=[span for b in first.get_text('dict',clip=area)['blocks'] for line in b.get('lines',[]) for span in line['spans']]
            assert len(spans)==2
            upper,lower=sorted(spans,key=lambda s:s['bbox'][1])
            assert upper['bbox'][3]<lower['bbox'][1]
            for span in spans:
                rect=fitz.Rect(span['bbox'])
                assert rect.x0>=area.x0 and rect.x1<=area.x1
                assert rect.y0>=area.y0 and rect.y1<=area.y1
                assert (rect.x0+rect.x1)/2==pytest.approx((area.x0+area.x1)/2,abs=.3)
        text=first.get_text(clip=fitz.Rect(table.x*mm,table.y*mm,table.right*mm,table.bottom*mm))
        ranges=[f'1-{c}' for c in counts if c]
        assert len([word for word in text.split() if word.startswith('1-')])==len(ranges)
        assert '分数' in text and '总分' in text
        # Score cells stay empty, and the signing row remains merged.
        score_area=fitz.Rect((table.x+15)*mm,(table.y+header_h+.2)*mm,(table.right-.2)*mm,(table.y+header_h+(table.h-header_h)/2-.2)*mm)
        assert not first.get_text(clip=score_area).strip()
