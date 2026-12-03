"""Web-only layout adapter; desktop pagination remains unchanged.

Manual placement tracks headers by major index, because a kind can recur.
The manual flow mirrors the shared engine; keep it aligned when migrating.
"""
from dataclasses import dataclass, field, fields, replace

from app.layout.pagination import _Engine, _Flow, _ColumnBlocks
from app.layout.subjective_blocks import build_boundary
from app.layout.types import HeaderLayout, SubjectiveBlockLayout, ValidationIssue
from app.layout.validation import validate_layout
from app.model.units import Rect
from web.spec import WEB_SEAL_LINE_INSET_MM


@dataclass
class WebSubjectiveBlock(SubjectiveBlockLayout):
    fill_slots: list[dict] | None = None
    continuations: list[dict] = field(default_factory=list)
    continuation_rect: Rect | None = None
    continuation_page_index: int = 0
    continuation_column_id: str = ""
    continuation_marker_ids: list[str] = field(default_factory=list)
    continuation_answer_roi: Rect | None = None

    def to_dict(self):
        data = super().to_dict()
        if self.fill_slots is not None:
            data["fill_slots"] = self.fill_slots
        if self.continuation_rect:
            data["continuation"] = {
                "question_id": self.question_id,
                "page_index": self.continuation_page_index or self.page_index,
                "column_id": self.continuation_column_id,
                "question_rect": self.continuation_rect.to_dict(),
                "answer_roi": self.continuation_answer_roi.to_dict(),
                "marker_ids": list(self.continuation_marker_ids),
            }
        if self.continuations:
            data["continuations"] = self.continuations
        return data


class WebEngine(_Engine):
    def _get_page(self, page_index):
        page = super()._get_page(page_index)
        frame = page.frame
        seal_x = (frame.frame_rect.x - WEB_SEAL_LINE_INSET_MM
                  if frame.seal_side == "left"
                  else frame.frame_rect.right + WEB_SEAL_LINE_INSET_MM)
        page.frame = replace(frame, seal_line_x=round(seal_x, 6))
        return page

    def _finalize_column(self, col_blocks):
        super()._finalize_column(col_blocks)
        for ghost, original in getattr(self, "split_continuations", []):
            if ghost not in col_blocks.blocks:
                continue
            rect = ghost.rect
            inset = self.spec.subjective_answer_inset_mm
            original.continuation_rect = rect
            original.continuation_page_index = ghost.page_index
            original.continuation_column_id = ghost.column_id
            original.continuation_marker_ids = list(ghost.marker_ids)
            original.continuation_answer_roi = Rect(rect.x + inset, rect.y + 2,
                                                     rect.w - 2 * inset, rect.h - 4)

    def _stretch_last_blocks(self, column_blocks):
        # Expansion is disposable whitespace, never written into question
        # heights, so inserting/moving a following question reclaims the space.
        ghosts = {id(ghost) for ghost, _ in getattr(self, "split_continuations", [])}
        explicit_ghosts = {id(ghost) for ghost, original in getattr(self, "split_continuations", [])
                           if original.question_id in getattr(self.project, "continuation_settings", {})}
        fixed = getattr(self.project, "fixed_height_ids", set())
        final_id = self.project.subjective_questions[-1].id if self.project.subjective_questions else None
        super()._stretch_last_blocks({key: column for key, column in column_blocks.items()
                                      if not column.blocks or (id(column.blocks[-1]) not in ghosts
                                      and (column.blocks[-1].question_id not in fixed
                                           or column.blocks[-1].question_id != final_id))})
        if self.project.layout_options.fill_last_block:
            originals = {id(ghost): original for ghost, original in getattr(self, "split_continuations", [])}
            order = [q.id for q in self.project.subjective_questions]
            placed = {b.question_id: b for page in self.pages for b in page.subjective_blocks}
            for column in column_blocks.values():
                if not column.blocks or id(column.blocks[-1]) not in ghosts:
                    continue
                ghost = column.blocks[-1]
                if id(ghost) in explicit_ghosts:
                    index = order.index(originals[id(ghost)].question_id)
                    following = placed.get(order[index + 1]) if index + 1 < len(order) else None
                    if following is None or following.column_id == ghost.column_id:
                        continue
                height = column.column.rect.bottom - ghost.rect.y
                if height > ghost.rect.h + 1e-6:
                    ghost.rect = Rect(ghost.rect.x, ghost.rect.y, ghost.rect.w, height)
                    ghost.answer_roi = Rect(ghost.answer_roi.x, ghost.answer_roi.y,
                                            ghost.answer_roi.w, max(4, height - 4))
        if not self.project.layout_options.fill_last_block or not self.project.subjective_questions:
            return
        for page in self.pages:
            left_blocks = [b for b in page.subjective_blocks if b.column_id.endswith("-L")]
            final = left_blocks[-1] if left_blocks else None
            if final is None:
                continue
            final_id = final.question_id
            if final_id in getattr(self.project, "primary_end_ids", set()):
                continue
            if any(original is final for _, original in getattr(self, "split_continuations", [])):
                continue
            right = page.frame.column("R")
            # Never cover existing content or extend into explicitly added pages.
            if any(b.column_id == right.column_id for b in page.subjective_blocks) or \
                    any(r.column_id == right.column_id for r in page.objective_rows) or \
                    any(h.column_id == right.column_id for h in page.section_headers):
                continue
            # Moving the following question out of the right column releases
            # both the rest of the left column and the whole right column.
            # A previously edited height must not leave a gap between them.
            left = page.frame.column("L")
            if final.rect.bottom < left.rect.bottom - 1e-6:
                height = left.rect.bottom - final.rect.y
                final.rect = Rect(final.rect.x, final.rect.y, final.rect.w, height)
                final.answer_roi = Rect(final.answer_roi.x, final.answer_roi.y,
                    final.answer_roi.w,
                    max(4.0, height - self.spec.subjective_header_height_mm - 4.0))
            rect = Rect(right.rect.x, right.content_top, right.rect.w,
                        right.rect.bottom - right.content_top)
            final.continuation_rect = rect
            final.continuation_page_index = page.page_index
            final.continuation_column_id = right.column_id
            inset = self.spec.subjective_answer_inset_mm
            final.continuation_answer_roi = Rect(rect.x + inset,
                rect.y + self.spec.subjective_header_height_mm, rect.w - 2 * inset,
                rect.h - self.spec.subjective_header_height_mm - 4)
            for top in (True, False):
                segment_id = final_id + "-continuation"
                boundary, markers = build_boundary(self.spec, page_index=page.page_index,
                    column=right, y=rect.y if top else rect.bottom,
                    above_qid=None if top else segment_id,
                    below_qid=segment_id if top else None,
                    shared=False, draggable=False, drag_kind="")
                boundary.above_question_id = None if top else final_id
                boundary.below_question_id = final_id if top else None
                page.boundaries.append(boundary)
                page.markers.extend(markers)
                final.continuation_marker_ids.extend(boundary.marker_ids)

    def _add_section_header(self, flow, rect, major):
        super()._add_section_header(flow, rect, major)
        header = self._get_page(flow.page_index).section_headers[-1]
        header.note = ""
        if major.category == "subjective":
            header.text = f"{major.major_label}、{major.name}（{major.subtotal:g} 分）"

    def _add_block_at(self, page_index, side, q, major, minor, y, column_blocks):
        block = super()._add_block_at(page_index, side, q, major, minor, y, column_blocks)
        block = WebSubjectiveBlock(**{f.name: getattr(block, f.name)
                                     for f in fields(SubjectiveBlockLayout)})
        self._get_page(page_index).subjective_blocks[-1] = block
        column_blocks[block.column_id].blocks[-1] = block
        block.section_id = f"sec-{major.major_index}-{major.kind}"
        return block

    def _place_auto_subjective(self, flow, subjective_majors, column_blocks):
        # Reuse the continuation flow, but choose columns with the web policy.
        self.manual_initial_key = (flow.page_index, flow.side)
        self._place_manual_subjective(subjective_majors, column_blocks,
                                      self.pages[0].header, auto_policy=True)

    def _place_manual_subjective(self, subjective_majors,
                                 column_blocks: dict[str, _ColumnBlocks],
                                 header: HeaderLayout, auto_policy: bool = False) -> None:
        """教师手动指定页/栏时：按锚点放置；未指定锚点的题跟随上一题。"""
        project = self.project
        q_by_id = {q.id: q for q in project.subjective_questions}
        major_of = {qid: item[0] for qid, item in project.major_index_map().items()}
        minor_of = {qid: item[1] for qid, item in project.major_index_map().items()}
        base = self._manual_base_y(header)
        slot_y: dict[tuple[int, str], float] = {}
        used_headers: set[int] = set()
        last_key: tuple[int, str] | None = None
        self.split_continuations = []
        ordered = [(n, q) for n, q in project.numbered_subjective()]
        first_nonfill_seen = False
        for index, (_number, q) in enumerate(ordered):
            continuation = project.continuation_settings.get(q.id)
            requested_height = (continuation.get("primary_height_mm") or q.height_mm) if continuation else q.height_mm
            if auto_policy:
                if last_key is None:
                    key = self.manual_initial_key
                    if q.start_new_page:
                        key = (key[0] + 1, "L")
                elif q.start_new_page:
                    key = (last_key[0] + 1, "L")
                elif q.kind == "fill" and ordered[index - 1][1].kind == "fill":
                    key = last_key
                else:
                    key = (last_key[0], "R") if last_key[1] == "L" else (last_key[0] + 1, "L")
                    # The first non-fill question may follow fill questions
                    # in page 1's right column when one third remains.
                    if (q.kind != "fill" and not first_nonfill_seen and
                            ordered[index - 1][1].kind == "fill" and
                            last_key == (1, "R")):
                        col = self._get_page(1).frame.column("R")
                        y = slot_y.get(last_key, base.get(last_key, col.content_top))
                        remaining = col.rect.bottom - y
                        if (remaining >= (col.rect.bottom - col.content_top) / 3 - 1e-6 and
                                remaining >= requested_height + 9.0 - 1e-6):
                            key = last_key
            elif q.slot_page is None or q.slot_column is None:
                key = last_key or getattr(self, "manual_initial_key", (1, "R"))
            else:
                key = (max(1, int(q.slot_page)), q.slot_column)
            if last_key is not None and (key[0], key[1] == "R") < \
                    (last_key[0], last_key[1] == "R"):
                key = last_key
            major = major_of[q.id]
            minor = minor_of[q.id]
            needs_header = major.major_index not in used_headers
            if auto_policy:
                col_capacity = self._get_page(key[0]).frame.column(key[1]).rect.h
                if requested_height > 2 * col_capacity - (9.0 if needs_header else 0.0):
                    self.issues.append(ValidationIssue(
                        "error", "subjective_block_too_tall",
                        f"第{major.major_label}{minor}题高度 {requested_height:.1f} mm，"
                        "超过当前自动排版最多两栏的答题区域；请缩小题高或手动分段。",
                        page_index=key[0], question_id=q.id,
                    ))
            split_height = None
            while True:
                page_index, side = key
                page = self._get_page(page_index)
                col = page.frame.column(side)
                y = slot_y.get(key, base.get(key, col.content_top))
                header_h = 9.0 if needs_header else 0.0
                if continuation:
                    available = col.rect.bottom - y - header_h
                    if available >= q.min_height_mm - 1e-6:
                        # A continued answer cannot stop midway through its
                        # source column. Its start follows the preceding edge.
                        requested_height = (min(requested_height, available)
                            if continuation.get("pin_to_bottom", True) else available)
                        break
                    # If its start is pushed into the continuation column,
                    # merge the two parts instead of leaving a stale tail.
                    continuation = None
                    requested_height = q.height_mm
                    next_flow = self._advance(_Flow(page_index, side, col, y))
                    key = (next_flow.page_index, next_flow.side)
                    continue
                if y + header_h + requested_height <= col.rect.bottom + 1e-6:
                    break
                # A manually moved question may start in the remaining space
                # of the previous right column and continue on the next left
                # column. The stored question height stays unchanged.
                available = col.rect.bottom - y - header_h
                first_height = min(available, requested_height - 16.0)
                image_fits = (not q.has_stem_image or
                              (lambda r: r[1] + r[3] + 2 <= first_height + 1e-6)(
                                  q.stem_rect_or_default(col.rect.w, q.height_mm)))
                taller_than_column = (requested_height + header_h >
                                      col.rect.bottom - col.content_top + 1e-6)
                moved_from_right_tail = (side == "R" and q.slot_page == page_index and
                                         q.id != project.subjective_questions[-1].id)
                if (not continuation and first_height >= q.min_height_mm and
                        (taller_than_column or (moved_from_right_tail and image_fits))):
                    split_height = first_height
                    break
                next_flow = self._advance(_Flow(page_index, side, col, y))
                key = (next_flow.page_index, next_flow.side)
            if continuation and continuation.get("primary_height_mm") and continuation.get("pin_to_bottom", True):
                bottom_start = col.rect.bottom - requested_height - (9.0 if needs_header else 0.0)
                if bottom_start > y:
                    prior = column_blocks.get(col.column_id)
                    if prior and prior.blocks:
                        last = prior.blocks[-1]
                        extra = bottom_start - last.rect.bottom
                        if extra > 0:
                            last.rect = Rect(last.rect.x, last.rect.y, last.rect.w,
                                             last.rect.h + extra)
                            last.answer_roi = Rect(last.answer_roi.x, last.answer_roi.y,
                                                   last.answer_roi.w, last.answer_roi.h + extra)
                        y = bottom_start
                    elif side == "R" and last_key == (page_index, "L") and index:
                        previous = ordered[index - 1][1]
                        left = page.frame.column("L")
                        left_column = column_blocks.get(left.column_id)
                        if (left_column and left_column.blocks and
                                left_column.blocks[-1].question_id == previous.id and
                                bottom_start - y >= 16):
                            original = left_column.blocks[-1]
                            ghost = self._add_block_at(page_index, "R",
                                replace(previous, height_mm=bottom_start - y),
                                major_of[previous.id], minor_of[previous.id], y,
                                column_blocks)
                            ghost.question_id = previous.id + "-continuation"
                            ghost.has_stem_image = False
                            ghost.stem_image_rect = None
                            page.subjective_blocks.pop()
                            self.split_continuations.append((ghost, original))
                            y = bottom_start
            if needs_header:
                flow = _Flow(page_index, side, col, y)
                self._add_section_header(flow, Rect(col.rect.x + 2.0, round(y, 6),
                                                    round(col.rect.w - 4.0, 6), 7.0), major)
                y += 9.0
                used_headers.add(major.major_index)
            if continuation:
                requested_height = col.rect.bottom - y
            block = self._add_block_at(page_index, side,
                replace(q, height_mm=split_height if split_height is not None else requested_height),
                major, minor, y, column_blocks)
            slot_y[key] = block.rect.bottom
            if split_height is None and not continuation:
                last_key = key
                if auto_policy and q.kind != "fill":
                    first_nonfill_seen = True
                continue
            next_flow = self._advance(_Flow(page_index, side, col, block.rect.bottom))
            next_key = (next_flow.page_index, next_flow.side)
            remaining = (continuation.get("continuation_height_mm", 50.0) if continuation
                         else q.height_mm - split_height)
            next_y = slot_y.get(next_key, base.get(next_key, next_flow.y))
            remaining = min(remaining, next_flow.column.rect.bottom - next_y)
            ghost = self._add_block_at(next_flow.page_index, next_flow.side,
                replace(q, height_mm=remaining), major, minor,
                next_y, column_blocks)
            ghost.question_id = q.id + "-continuation"
            ghost.has_stem_image = False
            ghost.stem_image_rect = None
            self._get_page(next_flow.page_index).subjective_blocks.pop()
            slot_y[next_key] = ghost.rect.bottom
            last_key = next_key
            self.split_continuations.append((ghost, block))
            if auto_policy and q.kind != "fill":
                first_nonfill_seen = True
        # 手动跳到后续页时，中间没有任何内容的页面视为显式空白答题页
        continuation_pages = {ghost.page_index for ghost, _ in self.split_continuations}
        for page in self.pages[1:]:
            if page.page_index not in continuation_pages and not page.objective_rows and not page.subjective_blocks:
                page.blank = True


def build_layout(project, *, validate=True):
    if getattr(project, "web_tiling", None) is not None:
        from web.tiling import TiledEngine
        result = TiledEngine(project).build()
    else:
        result = WebEngine(project).build()
    from web.fill import blank_geometry
    questions = {q.id: q for q in project.subjective_questions}
    for page in result.pages:
        for block in page.subjective_blocks:
            if block.kind == "fill" and questions[block.question_id].fill_blanks is not None:
                block.fill_slots = blank_geometry(questions[block.question_id], block.rect)
    if validate:
        validate_layout(result)
        continuation_only = {block.continuation_page_index
                             for page in result.pages for block in page.subjective_blocks
                             if block.continuation_page_index}
        continuation_only.update(part["page_index"] for page in result.pages
                                 for block in page.subjective_blocks for part in block.continuations)
        result.issues = [issue for issue in result.issues
                         if not (issue.page_index in continuation_only and
                                 issue.code in {"empty_page", "unused_page"})]
    else:
        result.issues = []
    return result
