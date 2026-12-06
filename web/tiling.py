"""Continuous ownership of web answer space; legacy files remain readable.

Starts are boundaries, not fixed question heights.  Only the terminal boundary
may remove space.  Continuations are derived rectangles, never saved tails.
"""
from copy import deepcopy
from dataclasses import replace
import math
from functools import lru_cache

from app.layout.pagination import _Engine, _Flow
from app.model.template_spec import page_frame
from app.model.units import Rect
from web.layout import WebEngine

CONTINUATION_MIN = 16.0


def column_index(position):
    return (position['page'] - 1) * 2 + (position['side'] == 'R')


def position_key(position):
    return column_index(position), round(position['y'], 6)


class TiledEngine(WebEngine):
    def __init__(self, project):
        super().__init__(project)
        self.tile = deepcopy(project.web_tiling)
        self.parts = []
        self.starts = {}
        self.minimums = {}
        self.base = {}
        if self.tile.get("reset"):
            for q in project.subjective_questions:
                q.fill_height_mm = None
        if not self.tile.get('starts'):
            seed = project.clone()
            seed.web_tiling = None
            seed.blank_pages = 0
            # Explicit automatic layout discards old manual placement constraints.
            if self.tile.get('reset'):
                for q in seed.subjective_questions:
                    q.slot_page = q.slot_column = None
                    q.start_new_page = False
                    q.fill_height_mm = None
                seed.continuation_settings = {}
                seed.fixed_height_ids = set()
                seed.primary_end_ids = set()
            for q in seed.subjective_questions:
                q.height_mm = max(q.height_mm, self._minimum(q), q.fill_height_mm or 0)
            layout = WebEngine(seed).build()
            starts = {}
            for page in layout.pages:
                for block in page.subjective_blocks:
                    top = block.rect.y
                    header = next((h for h in page.section_headers
                                   if h.major_index == block.major_index and
                                   h.column_id == block.column_id), None)
                    if block.minor_number == 1 and header:
                        top = header.rect.y
                    starts[block.question_id] = {'page': block.page_index,
                        'side': block.column_id[-1], 'y': top}
            self.tile = {'version': 1, 'starts': starts}
            if starts:
                last = starts[project.subjective_questions[-1].id]
                page = last['page'] + project.blank_pages
                self.tile['end'] = {'page': page, 'side': 'R',
                    'y': page_frame(self.spec, page).column('R').rect.bottom}
        # Page extension in old files is consumed exactly once.
        project.blank_pages = 0

    def _stretch_last_blocks(self, column_blocks):
        pass  # Every rectangle already has an owner and an exact end.

    def _column(self, index):
        return page_frame(self.spec, index // 2 + 1).column('R' if index % 2 else 'L')

    def _top(self, index):
        return self.base.get((index // 2 + 1, 'R' if index % 2 else 'L'),
                             self._column(index).content_top)

    def _position(self, index, y):
        return {'page': index // 2 + 1, 'side': 'R' if index % 2 else 'L', 'y': round(y, 6)}

    def _pieces(self, start, end):
        first, last = column_index(start), column_index(end)
        if first > last or position_key(start) >= position_key(end):
            raise ValueError('题目之间空间不足，请调整相邻题目位置。')
        pieces = []
        for index in range(first, last + 1):
            top = start['y'] if index == first else self._top(index)
            bottom = end['y'] if index == last else self._column(index).rect.bottom
            if top < self._top(index) - .001 or bottom > self._column(index).rect.bottom + .001:
                raise ValueError('答题区不能覆盖基本信息或客观题，也不能超出黑框。')
            if bottom > top + .001:
                pieces.append((index, top, bottom))
        if not pieces:
            raise ValueError('题目必须保留可用答题空间。')
        return pieces

    def _minimum(self, question):
        height = question.min_height_mm
        if question.kind == "fill" and question.fill_blanks is not None:
            from web.fill import minimum_height
            height = max(height, minimum_height(question, self._column(0).rect.w))
        if question.hint:
            # A conservative line estimate; avoid clipping the prompt on shrink.
            height = max(height, 16 + math.ceil(len(question.hint) / 38) * 4.5)
        if question.has_stem_image:
            rect = question.stem_rect or [12, 10, 80, 48]
            height = max(height, float(rect[1]) + float(rect[3]) + 4)
        return height

    def _place_auto_subjective(self, flow, subjective_majors, column_blocks):
        self._place_manual_subjective(subjective_majors, column_blocks, self.pages[0].header)

    def _place_manual_subjective(self, subjective_majors, column_blocks, header, **kwargs):
        questions = self.project.subjective_questions
        if not questions:
            self.project.web_tiling = {'version': 1}
            return
        self.base = self._manual_base_y(header)
        major_map = self.project.major_index_map()
        self.minimums = {q.id: self._minimum(q) for q in questions}
        saved = self.tile['starts']
        first_saved = saved.get(questions[0].id)
        if first_saved:
            first_index = column_index(first_saved)
            occupied = max(((page - 1) * 2 + (side == 'R') for page, side in self.objective_end), default=-1)
            if first_index < occupied or first_saved['y'] < self._top(first_index) - .001:
                # Growing objective sections can consume the former first
                # subjective column. Rebase rather than overlap or reject input.
                rebased = self.project.clone()
                rebased.web_tiling = {'version': 1, 'reset': True}
                self.tile = TiledEngine(rebased).tile
                saved = self.tile['starts']
        if any(q.id not in saved for q in questions):
            raise ValueError('题目位置不完整，请使用自动排版重新分配空间。')
        units = []
        fill_breaks = set(self.tile.get('fill_breaks', []))
        for q in questions:
            if q.kind == 'fill' and units and units[-1][0].kind == 'fill' and q.id not in fill_breaks:
                units[-1].append(q)
            else:
                units.append([q])
        used_headers = set()
        for unit_index, unit in enumerate(units):
            start = saved[unit[0].id]
            end = saved[units[unit_index + 1][0].id] if unit_index + 1 < len(units) else self.tile['end']
            major = major_map[unit[0].id][0]
            needs_header = major.major_index not in used_headers
            pieces = self._pieces(start, end)
            if unit[0].kind == 'fill' and unit_index + 1 < len(units):
                needed = sum(max(self.minimums[q.id], q.fill_height_mm or 0) for q in unit)
                available = sum(bottom-top for _, top, bottom in pieces) - (9 if needs_header else 0)
                deficit = max(0, needed - available)
                if deficit > .001:
                    # Borrow only from the following question; failure is transactional.
                    next_q = units[unit_index+1][0]
                    next_end = saved[units[unit_index+2][0].id] if unit_index+2 < len(units) else self.tile['end']
                    index = column_index(end)
                    limit = next_end['y'] if column_index(next_end) == index else self._column(index).rect.bottom
                    reserve = self.minimums[next_q.id] + 9
                    if end['y'] + deficit > limit - reserve + .001:
                        raise ValueError('填空题新增行所需空间不足，请先增加本题空间或移动后续题目。')
                    end = {**end, 'y': end['y'] + deficit}
                    saved[next_q.id] = end
                    pieces = self._pieces(start, end)
            if needs_header:
                index, top, bottom = pieces[0]
                col = self._column(index)
                self._add_section_header(_Flow(index // 2 + 1, col.side, col, top),
                    Rect(col.rect.x + 2, top, col.rect.w - 4, 7), major)
                pieces[0] = (index, top + 9, bottom)
                used_headers.add(major.major_index)
            if unit[0].kind == 'fill':
                if unit[0].id in fill_breaks and start['page'] > 1:
                    self._compact_fill_group(unit, pieces, major_map, column_blocks, needs_header)
                else:
                    self._fill_group(unit, pieces, major_map, column_blocks, needs_header)
            else:
                q = unit[0]
                original = None
                for part, (index, top, bottom) in enumerate(pieces):
                    minimum = self.minimums[q.id] if part == 0 else CONTINUATION_MIN
                    if bottom - top < minimum - .001:
                        raise ValueError(f'第{major.major_label}.{major_map[q.id][1]}题空间不足，'
                                         f'{"起始区域" if part == 0 else "续答区域"}至少需要 {minimum:g} mm。')
                    block = self._add_block_at(index // 2 + 1, 'R' if index % 2 else 'L',
                        replace(q, height_mm=bottom - top), major, major_map[q.id][1], top, column_blocks)
                    if original is None:
                        original = block
                        self.starts[q.id] = self._position(index, top - (9 if needs_header else 0))
                    else:
                        block.question_id = f'{q.id}-part-{index}'
                        block.has_stem_image = False
                        block.stem_image_rect = None
                        self._get_page(index // 2 + 1).subjective_blocks.pop()
                        self.parts.append((block, original))
        # Persist boundaries, not inferred heights or disposable extensions.
        self.project.web_tiling = {'version': 1, 'starts': self.starts,
            'end': deepcopy(self.tile['end']),
            'fill_breaks': sorted(fill_breaks),
            'minimums': self.minimums,
            'headers': {q.id: (9 if major_map[q.id][1] == 1 else 0) for q in questions},
            'columns': [dict(self._position(i, self._top(i)), top=self._top(i),
                bottom=self._column(i).rect.bottom) for i in range(60)]}
        for q in questions:
            start = self.starts[q.id]
            q.slot_page, q.slot_column = start['page'], start['side']
        self.project.continuation_settings = {}
        self.project.fixed_height_ids = set()
        self.project.primary_end_ids = set()
        self.project.placement_base_heights = {}

    def _compact_fill_group(self, unit, pieces, major_map, column_blocks, needs_header):
        """Keep a manually moved later-page fill run at its natural heights.

        A page break reserves the next page for these questions, but does not
        turn all whitespace before the following section into fill height.
        """
        piece = 0
        index, top, bottom = pieces[piece]
        for number, q in enumerate(unit):
            height = max(self.minimums[q.id], q.fill_height_mm or q.height_mm)
            while top + height > bottom + .001:
                piece += 1
                if piece >= len(pieces):
                    raise ValueError('目标页空间不足，无法容纳全部填空题。')
                index, top, bottom = pieces[piece]
            top = round(top, 6)
            height = round(height, 6)
            self.starts[q.id] = self._position(index, top - (9 if needs_header and number == 0 else 0))
            major, minor = major_map[q.id]
            self._add_block_at(index // 2 + 1, 'R' if index % 2 else 'L',
                replace(q, height_mm=height), major, minor, top, column_blocks)
            top = round(top + height, 6)

    def _fill_group(self, unit, pieces, major_map, column_blocks, needs_header):
        if len(pieces) > len(unit):
            raise ValueError('填空题数量不足以铺满这些栏，请将后续题目移近一些。')
        # Whole fill questions, distributed across columns; no stranded final fill.
        counts = [1] * len(pieces)
        for _ in range(len(unit) - len(pieces)):
            best = max(range(len(pieces)), key=lambda i: (pieces[i][2] - pieces[i][1]) / counts[i])
            counts[best] += 1
        # Prefer the existing even distribution, but respect multi-line/manual minima.
        required = [max(self.minimums[q.id], q.fill_height_mm or 0) for q in unit]
        prefix = [0]
        for height in required:
            prefix.append(prefix[-1] + height)
        @lru_cache(None)
        def partition(piece, start):
            if piece == len(pieces):
                return () if start == len(unit) else None
            capacity = pieces[piece][2] - pieces[piece][1]
            maximum = len(unit) - start - (len(pieces) - piece - 1)
            for count in sorted(range(1, maximum+1), key=lambda n: (abs(n-counts[piece]), n)):
                if prefix[start+count] - prefix[start] > capacity + .001:
                    continue
                tail = partition(piece+1, start+count)
                if tail is not None:
                    return (count, *tail)
            return None
        fitted = partition(0, 0)
        if fitted is None:
            raise ValueError('填空题组空间不足以容纳完整题目，请调整相邻题目或使用自动排版。')
        counts = fitted
        cursor = 0
        for (index, top, bottom), count in zip(pieces, counts):
            group = unit[cursor:cursor + count]
            minima = [self.minimums[q.id] for q in group]
            if sum(minima) > bottom - top + .001:
                raise ValueError('填空题组空间不足，无法容纳题图或最小答题区域。')
            # Explicit heights stay with their question. Unedited questions share the remainder.
            heights = [max(minimum, q.fill_height_mm or 0) for q, minimum in zip(group, minima)]
            if sum(heights) > bottom-top + .001:
                raise ValueError('空间不足以保留填空题手动高度，请调整相邻题目或使用自动排版。')
            pending = {i for i, q in enumerate(group) if q.fill_height_mm is None}
            remaining = bottom-top - sum(heights[i] for i in range(count) if i not in pending)
            if not pending:
                extra = (bottom-top-sum(heights))/count
                heights = [height+extra for height in heights]
            while pending:
                equal = remaining / len(pending)
                fixed = {i for i in pending if minima[i] > equal}
                if not fixed:
                    for i in pending:
                        heights[i] = equal
                    break
                for i in fixed:
                    remaining -= minima[i]
                pending -= fixed
            for q, height in zip(group, heights):
                major, minor = major_map[q.id]
                # Keep adjacent fill blocks exactly edge-to-edge after
                # distributing fractional spare space.  Accumulating the
                # unrounded quotient can otherwise leave a 1e-6 overlap
                # after enough newly-added fill questions.
                top = round(top, 6)
                height = round(height, 6)
                self.starts[q.id] = self._position(index, top - (9 if needs_header and cursor == 0 else 0))
                self._add_block_at(index // 2 + 1, 'R' if index % 2 else 'L',
                    replace(q, height_mm=height), major, minor, top, column_blocks)
                top = round(top + height, 6)
                cursor += 1

    def _finalize_column(self, col_blocks):
        _Engine._finalize_column(self, col_blocks)
        for ghost, original in self.parts:
            if ghost not in col_blocks.blocks:
                continue
            inset = self.spec.subjective_answer_inset_mm
            rect = ghost.rect
            roi = Rect(rect.x + inset, rect.y + 2, rect.w - 2 * inset, rect.h - 4)
            part = {'question_id': original.question_id, 'page_index': ghost.page_index,
                'column_id': ghost.column_id, 'question_rect': rect.to_dict(),
                'answer_roi': roi.to_dict(), 'marker_ids': list(ghost.marker_ids)}
            original.continuations.append(part)
            if original.continuation_rect is None:
                original.continuation_rect = rect
                original.continuation_page_index = ghost.page_index
                original.continuation_column_id = ghost.column_id
                original.continuation_answer_roi = roi
                original.continuation_marker_ids = list(ghost.marker_ids)


def validate_tiling(data):
    """Validate only persisted inputs; client geometry/minimum metadata is advisory."""
    if data is None:
        return
    if not isinstance(data, dict) or data.get('version') != 1:
        raise ValueError('不支持的平铺布局版本。')
    if 'reset' in data and not isinstance(data['reset'], bool):
        raise ValueError('自动排版设置格式有误。')
    starts = data.get('starts')
    if starts is None:
        return
    if not isinstance(starts, dict) or len(starts) > 200:
        raise ValueError('平铺题目位置格式有误。')
    if not starts:
        return
    for point in [*starts.values(), data.get('end')]:
        if not isinstance(point, dict):
            raise ValueError('平铺边界格式有误。')
        page, side, y = (point.get(key) for key in ('page', 'side', 'y'))
        if (type(page) is not int or not 1 <= page <= 30 or side not in ('L', 'R') or
                type(y) not in (int, float) or not math.isfinite(y) or not 0 <= y <= 600):
            raise ValueError('平铺边界超出有效页栏范围。')
