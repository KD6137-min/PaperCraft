"""Per-blank web editing geometry. Scan markers/QR continue to describe whole questions."""
import math

MIN_WIDTH = 12.0
GAP = 4.0
ROW_HEIGHT = 10.0
MAX_BLANKS = 30


def validate_blanks(question):
    if question.kind != 'fill':
        return
    if question.fill_blanks is None:
        question.fill_blanks = [dict(id=f'{question.id}-blank-1', score=question.score,
                                     width_mm=None, gap_mm=0, break_before=False)]
    blanks = question.fill_blanks
    if not isinstance(blanks, list) or not 1 <= len(blanks) <= MAX_BLANKS:
        raise ValueError('每道填空题须有 1 至 30 个空。')
    ids = set()
    for i, blank in enumerate(blanks):
        if not isinstance(blank, dict):
            raise ValueError('填空题小空数据格式有误。')
        bid = blank.get('id')
        if not isinstance(bid, str) or not bid or len(bid) > 160 or bid in ids:
            raise ValueError('小空编号重复或无效。')
        ids.add(bid)
        for key, low, high in [('score', 0, 1000), ('width_mm', MIN_WIDTH, 600), ('gap_mm', 0, 600)]:
            value = blank.get(key, 0 if key == 'gap_mm' else None)
            if key == 'width_mm' and value is None:
                continue
            if type(value) not in (float, int) or not math.isfinite(value) or not low <= value <= high:
                raise ValueError('小空分值或长度超出范围。')
        if type(blank.get('break_before', False)) is not bool:
            raise ValueError('小空换行设置无效。')
        if i == 0 and blank.get('break_before'):
            raise ValueError('第一个空之前不能添加空白行。')
    total = round(sum(blank['score'] for blank in blanks), 6)
    if total > 1000 or abs(total - question.score) > .000001:
        raise ValueError('本题总分必须等于各空分值之和，且不能超过 1000 分。')
    height = question.fill_height_mm
    if height is not None and (type(height) not in (int, float) or not math.isfinite(height) or not 14 <= height <= 1200):
        raise ValueError('填空题手动高度无效。')


def rows_for(question, block_width):
    available = block_width - 36.0
    rows, row, used = [], [], 0.0
    for i, blank in enumerate(question.fill_blanks or []):
        width = blank.get('width_mm') or MIN_WIDTH
        gap = blank.get('gap_mm', 0)
        needed = width + gap
        if needed > available + .001:
            raise ValueError('填写线超出本栏可用宽度，请先缩短填写线。')
        if row and (blank.get('break_before') or used + GAP + needed > available + .001):
            rows.append(row)
            row, used = [], 0.0
        if row:
            used += GAP
        row.append((i, blank))
        used += needed
    if row:
        rows.append(row)
    return rows


def content_top(question):
    top = 8.0
    if question.has_stem_image:
        rect = question.stem_rect or [12, 10, 80, 48]
        top = max(top, rect[1] + rect[3] + 3)
    return top


def minimum_height(question, block_width):
    return max(14.0, content_top(question) + 6 + ROW_HEIGHT * (len(rows_for(question, block_width)) - 1))


def blank_geometry(question, rect):
    rows = rows_for(question, rect.w)
    if rect.h + .001 < minimum_height(question, rect.w):
        raise ValueError('填空题高度不足，无法容纳所有填写行。')
    slots = []
    for row_index, row in enumerate(rows):
        remaining = rect.w - 36 - GAP * (len(row) - 1) - sum(b.get('gap_mm', 0) + (b.get('width_mm') or MIN_WIDTH) for _, b in row)
        auto_count = sum(b.get('width_mm') is None for _, b in row)
        x = rect.x + 24
        extra = rect.h - minimum_height(question, rect.w)
        y = rect.y + content_top(question) + 3.8 + row_index * ROW_HEIGHT + (row_index + 1) * extra / len(rows)
        for index, blank in row:
            gap = blank.get('gap_mm', 0)
            x += gap
            width = blank.get('width_mm') or MIN_WIDTH + (remaining / auto_count if auto_count else 0)
            slots.append(dict(id=blank['id'], index=index, row=row_index, score=blank['score'],
                              x=round(x, 6), y=round(y, 6), w=round(width, 6),
                              left_limit=round(x-gap, 6),
                              separator=index < len(question.fill_blanks) - 1,
                              rect=dict(x=round(x, 6), y=round(y-6, 6), w=round(width, 6), h=8)))
            x += width + GAP
    for i, slot in enumerate(slots):
        following = slots[i+1] if i+1 < len(slots) and slots[i+1]['row'] == slot['row'] else None
        slot['right_limit'] = following['x'] - GAP if following else rect.right - 12
    return slots
