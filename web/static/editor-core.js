import {moveTiledQuestion, insertTiledQuestion, reorderTiledQuestions} from "./tiled-editor.js";
// Pure editing operations, shared by the UI and its regression tests.
export const MIN_QUESTION_HEIGHTS = {fill:14,short:37,calculation:47,drawing:47,essay:52,comprehensive:52,english_writing:52,other:37};
export const EDGE_SNAP_MM = 8;

export function normalizeQuestionScore(value) {
  if (String(value).trim() === "" || !Number.isFinite(Number(value))) {
    throw new Error("请输入有效分值，原分值已保留。");
  }
  return Math.max(0, Math.min(1000, Number(value)));
}

export function sectionScoreTotals(project) {
  const objective = project.objective_sections.reduce((sum, section) =>
    sum + section.question_ids.length * section.score_per_question, 0);
  const subjective = project.subjective_questions.reduce((sum, question) => sum + question.score, 0);
  // Match the model's six-decimal precision without floating-point display noise.
  return {objective:Number(objective.toFixed(6)), subjective:Number(subjective.toFixed(6))};
}


export function freezeQuestionSlots(project, blocks) {
  for (const question of project.subjective_questions) {
    const block = blocks.get(question.id);
    if (block && (question.slot_page == null || question.slot_column == null)) {
      question.slot_page = block.page_index;
      question.slot_column = block.column_id.endsWith("-R") ? "R" : "L";
    }
    question.start_new_page = false;
  }
}

// A bottom-pinned start is a placement command, not a permanent constraint.
// Store the visible preceding area once so later shared-edge drags stay free.
export function settlePinnedStarts(project, blocks) {
  project.subjective_questions.forEach((question, index, questions) => {
    if (!question.web_continuation || question.web_continuation.pin_to_bottom === false) return;
    const block = blocks.get(question.id), previous = questions[index - 1];
    if (!block?.continuation) return;
    const prior = previous && blocks.get(previous.id);
    if (prior?.column_id === block.column_id) {
      previous.web_placement_base_height_mm ??= previous.height_mm;
      previous.height_mm = prior.question_rect.h;
      previous.web_fixed_height = true;
    } else if (prior?.continuation?.column_id === block.column_id) {
      previous.web_placement_base_height_mm ??= previous.height_mm;
      previous.web_continuation = {primary_height_mm:prior.question_rect.h,
        continuation_height_mm:prior.continuation.question_rect.h, pin_to_bottom:false};
      previous.height_mm = prior.question_rect.h + prior.continuation.question_rect.h;
      previous.web_fixed_height = true;
    }
    question.web_continuation = {primary_height_mm:block.question_rect.h,
      continuation_height_mm:block.continuation.question_rect.h, pin_to_bottom:false};
    question.height_mm = block.question_rect.h + block.continuation.question_rect.h;
  });
}

function followEditedEnd(project, id, end) {
  const index = project.subjective_questions.findIndex(q => q.id === id);
  const next = project.subjective_questions[index + 1];
  if (!next || !end) return;
  next.slot_page = end.page_index;
  next.slot_column = end.column_id.endsWith("-R") ? "R" : "L";
  if (next.web_continuation) next.web_continuation.pin_to_bottom = false;
}

export function applyContinuationResize(project, blocks, id, height) {
  const question = project.subjective_questions.find(q => q.id === id);
  const block = blocks.get(id);
  if (!question || !block) return;
  freezeQuestionSlots(project, blocks);
  settlePinnedStarts(project, blocks);
  const primary = block.question_rect.h;
  question.web_fixed_height = true;
  delete question.web_placement_base_height_mm;
  if (height === 0) {
    question.height_mm = primary;
    delete question.web_continuation;
    question.web_end_at_primary = true;
    followEditedEnd(project, id, block);
  } else {
    question.height_mm = primary + height;
    question.web_continuation = {primary_height_mm:primary,
      continuation_height_mm:height, pin_to_bottom:false};
    delete question.web_end_at_primary;
    const end = block.continuation || {page_index:block.page_index + (block.column_id.endsWith("-R") ? 1 : 0),
      column_id:block.column_id.endsWith("-R") ? `p${block.page_index+1}-L` : `p${block.page_index}-R`};
    followEditedEnd(project, id, end);
  }
}

export function boundaryResize(project, blocks, aboveId, belowId, deltaMM, columnBottom) {
  const above = project.subjective_questions.find(q => q.id === aboveId);
  const top = blocks.get(aboveId)?.question_rect;
  if (!above || !top) throw new Error("请等待预览更新后再调整题高。");
  const minimum = MIN_QUESTION_HEIGHTS[above.kind];
  // Each question owns its lower edge. Later questions keep their requested
  // heights and flow downward; the last visible area contracts automatically.
  const primaryCapacity=Math.max(top.h,columnBottom-top.y);
  let target=Math.max(minimum,Math.min(primaryCapacity+230,
    Math.round((top.h+deltaMM)*2)/2));
  const existing=above.web_continuation || blocks.get(aboveId)?.continuation;
  const snapEnd=Math.abs(target-primaryCapacity)<=EDGE_SNAP_MM;
  if(snapEnd) target=primaryCapacity;
  const delta=target-top.h;
  if (target>primaryCapacity+0.01) {
    const continuation={primary_height_mm:primaryCapacity,
      continuation_height_mm:Math.max(16,Math.round((target-primaryCapacity)*2)/2),
      pin_to_bottom:false};
    return {delta,heights:{[aboveId]:continuation.primary_height_mm+continuation.continuation_height_mm},
      displayHeights:{[aboveId]:continuation.primary_height_mm},continuation};
  }
  return {delta,heights:{[aboveId]:target},displayHeights:{[aboveId]:target},
    ...(existing?{removeContinuation:true}:{}),
    ...(snapEnd?{snapEnd:true}:{})};
}

export function applyBoundaryResize(project, blocks, change) {
  if (Math.abs(change.delta) < 0.001) return false;
  freezeQuestionSlots(project, blocks);
  settlePinnedStarts(project, blocks);
  for (const question of project.subjective_questions) {
    const block = blocks.get(question.id);
    if (question.id in change.heights) {
      delete question.web_placement_base_height_mm;
      question.height_mm=change.heights[question.id];
      if(change.snapEnd) delete question.web_fixed_height;
      else question.web_fixed_height=true;
      if(change.continuation) {
        question.web_continuation=change.continuation;
        delete question.web_end_at_primary;
      } else if(change.removeContinuation) {
        delete question.web_continuation;
        question.web_end_at_primary=true;
      }
      const end = change.continuation ? {page_index:block.page_index + (block.column_id.endsWith("-R") ? 1 : 0),
        column_id:block.column_id.endsWith("-R") ? `p${block.page_index+1}-L` : `p${block.page_index}-R`} : block;
      followEditedEnd(project, question.id, end);
    }
  }
  return true;
}

export function newQuestionId() {
  const bytes = new Uint8Array(12);
  // getRandomValues also works on ordinary HTTP intranet origins.
  crypto.getRandomValues(bytes);
  return `q-${Array.from(bytes, n => n.toString(16).padStart(2, "0")).join("")}`;
}

export function orderedQuestions(project) {
  return [...project.subjective_questions];
}

function chineseNumber(n) {
  const digits = "零一二三四五六七八九";
  if (n < 10) return digits[n];
  if (n < 100) return (n < 20 ? "" : digits[Math.floor(n / 10)]) + "十" + (n % 10 ? digits[n % 10] : "");
  return String(n);
}

export function questionGroups(project) {
  const groups = [];
  let major = project.objective_sections.filter(s => s.question_ids.length).length;
  for (const question of project.subjective_questions) {
    if (!groups.length || groups.at(-1).kind !== question.kind) {
      groups.push({label:chineseNumber(++major), kind:question.kind, questions:[]});
    }
    groups.at(-1).questions.push(question);
  }
  return groups;
}

export function displayNumbers(project) {
  return Object.fromEntries(questionGroups(project).flatMap(group =>
    group.questions.map((q, index) => [q.id, `${group.label}.${index + 1}`])));
}

export function insertQuestion(project, selectedId, question, beforeId = null) {
  if(project.web_tiling) return insertTiledQuestion(project,selectedId,question,beforeId);
  const items = project.subjective_questions;
  const beforeIndex = items.findIndex(q => q.id === beforeId);
  if (beforeIndex >= 0) {
    question.slot_page = items[beforeIndex].slot_page ?? null;
    question.slot_column = items[beforeIndex].slot_column ?? null;
    items.splice(beforeIndex, 0, question);
    return;
  }
  const index = items.findIndex(q => q.id === selectedId);
  const previous = index >= 0 ? items[index] : items.at(-1);
  // In manual layout an unanchored question follows its predecessor.
  question.slot_page = previous?.slot_page ?? null;
  question.slot_column = previous?.slot_column ?? null;
  items.splice(index >= 0 ? index + 1 : items.length, 0, question);
}

export function reorderQuestions(project, blocks, ids, targetId, after = false) {
  const original = project.subjective_questions;
  const movingIds = new Set(ids);
  if (!ids.length || movingIds.has(targetId)) return false;
  if (ids.some(id => !original.some(q => q.id === id))) return false;
  const moving = original.filter(q => movingIds.has(q.id));
  const remaining = original.filter(q => !movingIds.has(q.id));
  const target = remaining.findIndex(q => q.id === targetId);
  if (target < 0) return false;
  remaining.splice(target + (after ? 1 : 0), 0, ...moving);
  if (remaining.every((q, index) => q.id === original[index].id)) return false;
  if(project.web_tiling) { reorderTiledQuestions(project,remaining); return true; }
  // Page/column positions belong to positions in the sequence; content and
  // images belong to IDs. This prevents a dragged question's old anchor from
  // forcing all the following questions onto a later page.
  const slots = original.map(q => {
    const block = blocks.get(q.id);
    if (!block) throw new Error("请等待预览更新后再调整排序。");
    return {page:block.page_index, side:block.column_id.endsWith("-R") ? "R" : "L"};
  });
  remaining.forEach((q, index) => {
    q.slot_page = slots[index].page; q.slot_column = slots[index].side;
    q.start_new_page = false;
  });
  project.subjective_questions = remaining;
  return true;
}

export function moveQuestion(project, blocks, id, action) {
  if(project.web_tiling) return moveTiledQuestion(project,id,action);
  const items = orderedQuestions(project);
  const index = items.findIndex(item => item.id === id);
  const block = blocks.get(id);
  if (index < 0 || !block) throw new Error("请等待预览更新后再移动题目。");
  const sideOf = b => b.column_id.endsWith("-R") ? "R" : "L";
  const slotKey = (page, side) => page * 2 + (side === "R" ? 1 : 0);
  let page = block.page_index;
  let side = sideOf(block);
  if (action === "prev") { page = Math.max(1, page - 1); side = "R"; }
  else if (action === "next") { page++; side = "L"; }
  else if (action === "left") side = "L";
  else if (action === "right") side = "R";
  else throw new Error("未知的移动操作。");
  if (page > 30) throw new Error("最多支持 30 页。");
  const previous = index > 0 ? blocks.get(items[index - 1].id) : null;
  if (previous && slotKey(page, side) < slotKey(previous.page_index, sideOf(previous))) {
    throw new Error(`前一道题仍在第 ${previous.page_index} 页${sideOf(previous) === "R" ? "右" : "左"}栏；请先移动前一道题，或拖动题目卡片调整题序。`);
  }
  if (page === block.page_index && side === sideOf(block)) return false;
  for (const item of items) {
    const location = blocks.get(item.id);
    if (location) { item.slot_page = location.page_index; item.slot_column = sideOf(location); }
    item.start_new_page = false;
  }
  items[index].slot_page = page;
  items[index].slot_column = side;
  if(items[index].web_placement_base_height_mm != null) {
    items[index].height_mm = items[index].web_placement_base_height_mm;
    delete items[index].web_placement_base_height_mm;
  }
  delete items[index].web_continuation;
  delete items[index].web_fixed_height;
  delete items[index].web_end_at_primary;
  if(index > 0) delete items[index-1].web_end_at_primary;
  for (const later of items.slice(index + 1)) {
    if (slotKey(later.slot_page || 1, later.slot_column || "L") < slotKey(page, side)) {
      later.slot_page = page;
      later.slot_column = side;
    } else { page = later.slot_page; side = later.slot_column; }
  }
  project.subjective_questions = items;
  return true;
}

export function adjacentQuestion(project, id, delta) {
  const items = orderedQuestions(project);
  const index = items.findIndex(q => q.id === id);
  if (index < 0 || ![-1, 1].includes(delta)) return null;
  const adjacent = items[index + delta];
  return adjacent?.kind === items[index].kind ? adjacent : null;
}

export function swapQuestion(project, blocks, id, delta) {
  const items = orderedQuestions(project);
  const index = items.findIndex(q => q.id === id);
  const adjacent = adjacentQuestion(project, id, delta);
  if (!adjacent) return false;
  const question = items[index];
  if (!blocks.has(id) || !blocks.has(adjacent.id)) throw new Error("请等待预览更新后再交换题目。");
  if(project.web_tiling) {
    [items[index],items[index+delta]]=[items[index+delta],items[index]];
    reorderTiledQuestions(project,items); return true;
  }
  // Freeze the visible slots, then exchange both order and slot anchors. Image,
  // score and question content stay attached to their original question IDs.
  for (const item of items) {
    const block = blocks.get(item.id);
    if (block) {
      item.slot_page = block.page_index;
      item.slot_column = block.column_id.endsWith("-R") ? "R" : "L";
    }
    item.start_new_page = false;
  }
  [question.slot_page, adjacent.slot_page] = [adjacent.slot_page, question.slot_page];
  [question.slot_column, adjacent.slot_column] = [adjacent.slot_column, question.slot_column];
  [items[index], items[index + delta]] = [adjacent, question];
  project.subjective_questions = items;
  return true;
}

export function previewSize(availableWidth, widthMM, heightMM, zoom = 100) {
  const width = Math.max(1, availableWidth) * zoom / 100;
  return {width, height: width * heightMM / widthMM};
}

export function fitImageRect(rect, block) {
  let [x, y, width, height] = rect;
  const scale = Math.min(1, (block.w - 4) / width, (block.h - 4) / height);
  width *= scale; height *= scale;
  x = Math.max(2, Math.min(x, block.w - width - 2));
  y = Math.max(2, Math.min(y, block.h - height - 2));
  return [x, y, width, height];
}

export function initialImageRect(width, height, block) {
  const scale = Math.min(70 / width, (block.w - 4) / width, (block.h - 4) / height);
  return fitImageRect([10, 10, width * scale, height * scale], block);
}

export function resizeImageRect(rect, dx, dy, corner, block) {
  const [x, y, width, height] = rect;
  const west = corner.includes("w"), north = corner.includes("n");
  const sx = west ? -1 : 1, sy = north ? -1 : 1;
  // Project pointer motion onto the aspect-ratio diagonal, supporting both axes.
  const factor = 1 + (sx * dx * width + sy * dy * height) / (width * width + height * height);
  const anchorX = west ? x + width : x, anchorY = north ? y + height : y;
  const maxW = west ? anchorX - 2 : block.w - anchorX - 2;
  const maxH = north ? anchorY - 2 : block.h - anchorY - 2;
  const scale = Math.min(Math.max(Math.min(2 / width, 2 / height), factor), maxW / width, maxH / height);
  const w = width * scale, h = height * scale;
  return [west ? anchorX - w : anchorX, north ? anchorY - h : anchorY, w, h];
}
