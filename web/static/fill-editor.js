// Blank IDs and scores stay attached to content, independent of question numbering.
export const MAX_BLANKS=30, MIN_BLANK_WIDTH=12;
const round=n=>Number(n.toFixed(6));
export function ensureBlanks(q) {
  if(q.kind!=='fill')return [];
  return q.fill_blanks ||= [{id:`${q.id}-blank-1`,score:q.score,width_mm:null,gap_mm:0,break_before:false}];
}
export function distributeScore(total,weights) {
  if(!Number.isFinite(total) || total<0 || total>1000)throw new Error('本题分值须为0至1000。');
  if(!weights.length)return [];
  const scale=Number.isInteger(total)?1:1000000;
  const units=Math.round(total*scale), sum=weights.reduce((n,w)=>n+w,0);
  const shares=weights.map(w=>units*(sum?w/sum:1/weights.length));
  const values=shares.map(Math.floor);
  const order=shares.map((s,i)=>i).sort((a,b)=>(shares[b]-values[b])-(shares[a]-values[a]) || a-b);
  for(let n=units-values.reduce((a,b)=>a+b,0),i=0;i<n;i++)values[order[i%order.length]]++;
  return values.map(n=>n/scale);
}
export function setFillTotal(q,total) {
  const blanks=ensureBlanks(q), values=distributeScore(total,blanks.map(b=>b.score));
  blanks.forEach((b,i)=>b.score=values[i]);q.score=round(total);
}
export function setBlankScore(q,id,value) {
  if(!Number.isFinite(value) || value<0 || value>1000)throw new Error('小空分值须为0至1000。');
  const blanks=ensureBlanks(q), blank=blanks.find(b=>b.id===id);
  if(!blank)throw new Error('请先选中一个空。');
  const total=round(blanks.reduce((n,b)=>n+(b===blank?value:b.score),0));
  if(total>1000)throw new Error('本题总分不能超过1000。');
  blank.score=round(value);q.score=total;
}
export function addBlank(q,id) {
  const blanks=ensureBlanks(q);
  if(blanks.length>=MAX_BLANKS)throw new Error('每道填空题最多30个空。');
  if(blanks.some(b=>b.id===id))throw new Error('小空编号重复。');
  blanks.push({id,score:0,width_mm:null,gap_mm:0,break_before:false});
  const values=distributeScore(q.score,blanks.map(()=>1));blanks.forEach((b,i)=>b.score=values[i]);
}
export function removeBlank(q,id) {
  const blanks=ensureBlanks(q), index=blanks.findIndex(b=>b.id===id);
  if(index<0 || blanks.length===1)throw new Error('至少保留一个空；删除整题请使用“删除本题”。');
  const removed=blanks.splice(index,1)[0];
  if(blanks[index] && removed.break_before)blanks[index].break_before=true;
  blanks[0].break_before=false;
  const values=distributeScore(q.score,blanks.map(()=>1));blanks.forEach((b,i)=>b.score=values[i]);
}
// Match the server's row packing; automatic lines reserve their minimum width.
function blankRows(blanks,available) {
  const rows=[];let row=[],used=0;
  for(const b of blanks) {
    const needed=(b.width_mm??MIN_BLANK_WIDTH)+(b.gap_mm||0);
    if(row.length && (b.break_before || used+4+needed>available+.001)) {
      rows.push(row);row=[];used=0;
    }
    used+=(row.length?4:0)+needed;row.push(b);
  }
  if(row.length)rows.push(row);
  return rows;
}
export function toggleBlankBreak(q,id,blockWidth) {
  const blanks=ensureBlanks(q), i=blanks.findIndex(b=>b.id===id);
  if(i<=0)throw new Error('请选中第二个或后面的空。');
  if(!blanks[i].break_before){blanks[i].break_before=true;return;}
  if(!Number.isFinite(blockWidth) || blockWidth<=36)throw new Error('请等待预览更新。');
  const available=blockWidth-36, candidate=blanks.map(b=>({...b}));
  const rows=blankRows(candidate,available), rowIndex=rows.findIndex(row=>row.some(b=>b.id===id));
  const previous=rows[rowIndex-1], current=rows[rowIndex];
  const capacity=Math.floor((available+4+.001)/(MIN_BLANK_WIDTH+4));
  if(!previous || previous.length>=capacity)throw new Error('上一行已达到最小填写长度，无法合并；请先调整前面的换行位置。');
  // Merge both rows when possible. Excess trailing blanks may naturally wrap,
  // but the selected blank must really rejoin the previous blank.
  const merged=[...previous,...current].slice(0,capacity);
  const minimum=merged.length*MIN_BLANK_WIDTH+4*(merged.length-1);
  const extra=merged.reduce((sum,b)=>sum+(b.width_mm??MIN_BLANK_WIDTH)-MIN_BLANK_WIDTH+(b.gap_mm||0),0);
  if(minimum+extra>available+.001) {
    const ratio=Math.max(0,(available-minimum)/extra);
    for(const b of merged) {
      if(b.width_mm!=null)b.width_mm=round(MIN_BLANK_WIDTH+(b.width_mm-MIN_BLANK_WIDTH)*ratio);
      b.gap_mm=round((b.gap_mm||0)*ratio);
    }
  }
  candidate[i].break_before=false;
  if(!blankRows(candidate,available).some(row=>row.includes(candidate[i-1]) && row.includes(candidate[i]))) {
    throw new Error('上一行空间不足，无法合并；请先调整前面的填写线或换行位置。');
  }
  // Commit only after checking the visible result, never just change the button label.
  q.fill_blanks=candidate;
}
export function resizeBlank(q,slots,id,edge,delta) {
  const slot=slots.find(b=>b.id===id);if(!slot)throw new Error('请等待预览更新。');
  // Freeze this row only; the opposite edge and neighbouring blanks remain stationary.
  const row=slots.filter(b=>b.row===slot.row), blanks=ensureBlanks(q);
  row.forEach(s=>{const b=blanks.find(b=>b.id===s.id);b.width_mm=s.w;b.gap_mm=round(s.x-s.left_limit);});
  const blank=blanks.find(b=>b.id===id);
  let left=slot.x,right=slot.x+slot.w;
  if(edge==='left')left=Math.max(slot.left_limit,Math.min(right-MIN_BLANK_WIDTH,left+delta));
  else right=Math.min(slot.right_limit,Math.max(left+MIN_BLANK_WIDTH,right+delta));
  blank.width_mm=round(right-left);blank.gap_mm=round(left-slot.left_limit);
  const next=row[row.indexOf(slot)+1];
  if(next)blanks.find(b=>b.id===next.id).gap_mm=round(next.x-right-4);
  return {x:left,w:right-left};
}
// Preserve the other fill heights when dragging an internal shared boundary.
export function fillBoundaryChange(project,blocks,nextId,rawY) {
  const list=project.subjective_questions,i=list.findIndex(q=>q.id===nextId);
  if(!nextId && list.at(-1)?.kind==='fill') {
    const q=list.at(-1),block=blocks.get(q.id),end=project.web_tiling.end;
    const column=project.web_tiling.columns.find(c=>c.page===block.page_index && c.side===block.column_id.at(-1));
    const y=Math.max(block.question_rect.y+project.web_tiling.minimums[q.id],Math.min(column.bottom,rawY));
    return {y,delta:y-end.y,before:q.id,after:null,position:{...end,y},label:'调整末题高度 · 保留最小高度'};
  }
  const before=list[i-1],after=list[i],a=blocks.get(before?.id),b=blocks.get(after?.id);
  if(!a || !b || a.column_id!==b.column_id || a.page_index!==b.page_index || (before.kind!=='fill' && after.kind!=='fill'))return null;
  const start=project.web_tiling.starts[after.id], original=start.y;
  const minA=project.web_tiling.minimums[before.id],minB=project.web_tiling.minimums[after.id];
  let extra=0;
  if(before.kind==='fill' && after.kind==='fill') {
    let end=i;while(list[end]?.kind==='fill')end++;
    const following=blocks.get(list[end]?.id);
    if(following?.column_id===b.column_id && following.page_index===b.page_index)
      extra=Math.max(0,following.question_rect.h-project.web_tiling.minimums[list[end].id]);
  }
  const lower=original-(a.question_rect.h-minA),upper=original+b.question_rect.h-minB+extra;
  const y=Math.max(lower,Math.min(upper,rawY));
  const label=rawY<lower?'已达到前题的最小高度':rawY>upper?'已达到后题的最小高度':'调整相邻题目空间 · 保留最小高度';
  return {y,delta:y-original,before:before.id,after:after.id,position:{...start,y},label};
}
export function applyFillBoundary(project,blocks,change) {
  const list=project.subjective_questions;
  // Freeze affected contiguous fill groups, not unrelated groups elsewhere.
  const affected=new Set();
  for(const id of [change.before,change.after]) {
    let i=list.findIndex(q=>q.id===id);if(list[i]?.kind!=='fill')continue;
    let lo=i,hi=i;while(list[lo-1]?.kind==='fill')lo--;while(list[hi+1]?.kind==='fill')hi++;
    for(let j=lo;j<=hi;j++)affected.add(list[j].id);
  }
  for(const q of list)if(affected.has(q.id)) {
    q.fill_height_mm=round(blocks.get(q.id).question_rect.h+(q.id===change.before?change.delta:q.id===change.after?-Math.min(change.delta,blocks.get(q.id).question_rect.h-project.web_tiling.minimums[q.id]):0));
  }
  const i=list.findIndex(q=>q.id===change.after);
  if(!change.after)project.web_tiling.end=change.position;
  else if(list[i-1].kind!=='fill' || list[i].kind!=='fill')project.web_tiling.starts[change.after]=change.position;
}
