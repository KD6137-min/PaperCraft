// Tiled boundaries are persisted independently of question heights.
export const TILE_SNAP_MM = 12;
export const CONTINUATION_MIN_MM = 16;
export const tileColumn = p => (p.page-1)*2+(p.side==='R'?1:0);
export const tileCompare = (a,b) => tileColumn(a)-tileColumn(b) || a.y-b.y;
export const tilePosition = (column,y) => ({page:Math.floor(column/2)+1,side:column%2?'R':'L',y});
export function tileGeometry(project,index) {
  if(index<0 || index>=60) throw new Error('答题卡最多支持30页。');
  return project.web_tiling.columns[index];
}
export function tileMinimum(project,id) {
  const q=project.subjective_questions.find(q=>q.id===id);
  if(!q) return CONTINUATION_MIN_MM;
  const base={fill:14,short:37,calculation:47,drawing:47,essay:52,comprehensive:52,english_writing:52,other:37}[q.kind] || 37;
  const rect=q.stem_image?.rect;
  return Math.max(base,project.web_tiling.minimums?.[id] || 0,
    q.stem_image?.data?(rect?rect[1]+rect[3]+4:62):0,
    q.hint?16+Math.ceil(q.hint.length/38)*4.5:0)+(project.web_tiling.headers?.[id] || 0);
}
function endOf(project,id) {
  const list=project.subjective_questions, i=list.findIndex(q=>q.id===id);
  return list[i+1]?project.web_tiling.starts[list[i+1].id]:project.web_tiling.end;
}
function fullPageEnd(project,page) {
  const c=(page-1)*2+1;
  return tilePosition(c,tileGeometry(project,c).bottom);
}
function compactFillEnd(project,first,last,column) {
  const list=project.subjective_questions, tile=project.web_tiling;
  let geometry=tileGeometry(project,column);
  let y=geometry.top+(tile.headers?.[list[first].id] || 0);
  for(let i=first;i<=last;i++) {
    const q=list[i];
    const height=Math.max(tile.minimums?.[q.id] || 14,q.fill_height_mm || q.height_mm || 14);
    if(height>geometry.bottom-geometry.top+.001)throw new Error('填空题高度超过单栏可用空间。');
    if(y+height>geometry.bottom+.001) {
      column++;
      geometry=tileGeometry(project,column);
      y=geometry.top;
    }
    y+=height;
  }
  return tilePosition(column,y);
}
function settleFollowingStarts(project,first,afterFill) {
  const tile=project.web_tiling,list=project.subjective_questions;
  let required=afterFill;
  for(let i=first;i<list.length;i++) {
    const q=list[i],old=tile.starts[q.id];
    let column=tileColumn(old),y=old.y;
    if(tileCompare(old,required)<0) {column=tileColumn(required);y=required.y;}
    let geometry=tileGeometry(project,column);
    const minimum=tileMinimum(project,q.id);
    if(y+minimum>geometry.bottom+.001) {
      column++;
      geometry=tileGeometry(project,column);
      y=geometry.top;
      if(y+minimum>geometry.bottom+.001)throw new Error('题目高度超过单栏可用空间。');
    }
    const position=tilePosition(column,y);
    tile.starts[q.id]=position;
    required=tilePosition(column,y+minimum);
  }
  if(tileCompare(tile.end,required)<0)
    tile.end=fullPageEnd(project,tile.starts[list.at(-1).id].page);
}
export function addTiledPage(project) {
  const last=project.subjective_questions.at(-1);
  if(!last || last.kind==='fill') throw new Error('请先添加一道非填空主观题，再新增续答页。');
  const page=project.web_tiling.end.page+1;
  project.web_tiling.end=fullPageEnd(project,page);
}
export function moveTiledQuestion(project,id,action) {
  const tile=project.web_tiling, list=project.subjective_questions;
  const i=list.findIndex(q=>q.id===id), moving=list[i], start=tile.starts[id];
  if(!moving || !start) throw new Error('请等待预览更新。');
  if(moving.kind==='fill') throw new Error('填空题按组分配空间，请移动相邻的非填空主观题。');
  const oldColumn=tileColumn(start);
  const column=action==='prev'?(start.page-2)*2+1:action==='next'?start.page*2:
    action==='left'?(start.page-1)*2:action==='right'?(start.page-1)*2+1:null;
  if(column==null) throw new Error('未知移动操作。');
  const geometry=tileGeometry(project,column);
  if(column===oldColumn) return false;
  if(i===0) throw new Error('第一题前没有可接管空间的题目，不能留下空白页栏。');
  const previous=list[i-1];
  if(previous && tileColumn(tile.starts[previous.id])>column)
    throw new Error('不能越过前一道题，请先调整题序或移动前一道题。');
  // Find owners already in the destination, and later starts crossed by moving forward.
  const owners=list.filter((q,j)=> {
    if(q.id===id) return true;
    if(q.kind==='fill') return false;
    const begin=tile.starts[q.id], end=endOf(project,q.id);
    return tileColumn(begin)===column ||
      (tileColumn(begin)<column && tileCompare(end,tilePosition(column,geometry.top))>0 && j<i) ||
      (j>i && tileColumn(begin)<column);
  });
  let top=geometry.top;
  // Respect fixed fill/header/objective occupancy above the destination region.
  const first=owners[0], firstIndex=list.findIndex(q=>q.id===first.id);
  const before=list[firstIndex-1];
  if(before?.kind==='fill') {
    if(tileColumn(tile.starts[first.id])===column) top=Math.max(top,tile.starts[first.id].y);
    else if(column<oldColumn && tileColumn(tile.starts[before.id])<=column) {
      let groupFirst=firstIndex-1;
      while(groupFirst>0 && list[groupFirst-1].kind==='fill')groupFirst--;
      const groupStart=tile.starts[list[groupFirst].id];
      const groupTop=tileColumn(groupStart)===column?groupStart.y:geometry.top;
      const groupHeight=(geometry.bottom-groupTop)/(owners.length+1);
      if(tileColumn(groupStart)===column && groupHeight<list.slice(groupFirst,firstIndex).reduce((n,q)=>n+tileMinimum(project,q.id),0))
        throw new Error('填空题组空间不足，无法与移入题目平分本栏。');
      top=groupTop+groupHeight;
    }
  }
  const height=(geometry.bottom-top)/owners.length;
  const changes=[];
  for(const [n,q] of owners.entries()) {
    const old=tile.starts[q.id], spanning=tileColumn(old)<column && q.id!==id && list.indexOf(q)<i;
    const minimum=spanning?CONTINUATION_MIN_MM:tileMinimum(project,q.id);
    if(height<minimum-.001) throw new Error('目标栏空间不足，无法平分并容纳题目或题图。');
    if(!spanning) changes.push([q.id,tilePosition(column,top+n*height)]);
  }
  for(const [qid,position] of changes)tile.starts[qid]=position;
  const last=list.at(-1), lastStart=tile.starts[last.id];
  if(id===last.id || tileCompare(lastStart,tile.end)>=0)
    tile.end=fullPageEnd(project,lastStart.page);
  return true;
}

// Move a fill group suffix forward, or the current page's prefix backward.
// Persisted breaks keep the resulting page portions separate. Later-page fill
// questions remain compact so following subjective questions can use the rest.
export function moveTiledFillGroup(project,id,action) {
  const tile=project.web_tiling, list=project.subjective_questions;
  const index=list.findIndex(q=>q.id===id), question=list[index], start=tile?.starts?.[id];
  if(!question || question.kind!=='fill' || !start) throw new Error('请等待预览更新。');
  if(!['fill-prev-page','fill-next-page'].includes(action)) throw new Error('未知移动操作。');
  let first=index;
  while(first>0 && list[first-1].kind==='fill') first--;
  let last=index;
  while(last+1<list.length && list[last+1].kind==='fill') last++;
  const targetPage=action==='fill-prev-page'?start.page-1:start.page+1;
  if(targetPage<1 || targetPage>30) throw new Error('最多支持 30 页。');
  const targetColumn=(targetPage-1)*2+(action==='fill-prev-page'?1:0);
  const geometry=tileGeometry(project,targetColumn);
  const breaks=new Set(tile.fill_breaks || []);
  if(action==='fill-prev-page' && index>first) {
    // A backward move takes the fill questions from the start of this page
    // through the selected question. The later questions remain on this page.
    // Moving the whole suffix back can report a false capacity error even
    // when there is room for the selected question.
    let pageFirst=index;
    while(pageFirst>first && tile.starts[list[pageFirst-1].id].page===start.page) pageFirst--;
    const movingFirst=list[pageFirst], following=list[index+1];
    const next=list[last+1];
    const sourceColumn=(start.page-1)*2;
    const oldEnd=next?compactFillEnd(project,pageFirst,last,sourceColumn):null;
    const nextWasAdjacent=next && tileCompare(tile.starts[next.id],oldEnd)===0;
    breaks.delete(movingFirst.id);
    tile.starts[movingFirst.id]=structuredClone(tile.starts[list[first].id]);
    if(following) {
      if(following.kind==='fill') breaks.add(following.id);
      tile.starts[following.id]=tilePosition(sourceColumn,tileGeometry(project,sourceColumn).top);
      if(nextWasAdjacent) {
        tile.starts[next.id]=compactFillEnd(project,index+1,last,sourceColumn);
        settleFollowingStarts(project,last+1,tile.starts[next.id]);
      }
    } else {
      tile.end=tilePosition(targetColumn,geometry.bottom);
    }
    tile.fill_breaks=[...breaks];
    return {first:movingFirst.id,last:list[index].id,movedFrom:pageFirst,targetPage};
  }
  if(index>first || targetPage>1) breaks.add(id);
  else breaks.delete(id);
  tile.fill_breaks=[...breaks];
  tile.starts[id]=tilePosition(targetColumn,geometry.top);
  const next=list[last+1];
  if(next) {
    const end=compactFillEnd(project,index,last,targetColumn);
    settleFollowingStarts(project,last+1,end);
  } else {
    const endColumn=(targetPage-1)*2+1;
    tile.end=tilePosition(endColumn,tileGeometry(project,endColumn).bottom);
  }
  return {first:list[first].id,last:list[last].id,movedFrom:index,targetPage};
}

function refreshHeaders(project) {
  const list=project.subjective_questions;
  project.web_tiling.headers=Object.fromEntries(list.map((q,i)=>[q.id,i===0 || list[i-1].kind!==q.kind?9:0]));
}
function rebalanceColumn(project,column) {
  const tile=project.web_tiling;
  const items=project.subjective_questions.filter(q=>tileColumn(tile.starts[q.id])===column);
  if(!items.length)return;
  refreshHeaders(project);
  const top=Math.min(...items.map(q=>tile.starts[q.id].y));
  const bottom=tileColumn(tile.end)===column?tile.end.y:tileGeometry(project,column).bottom;
  const minima=items.map(q=>tileMinimum(project,q.id));
  let spare=bottom-top-minima.reduce((a,b)=>a+b,0);
  if(spare<-.001)throw new Error('当前栏无法容纳新增题目，请先腾出空间或新增一页。');
  const flexible=items.filter(q=>q.kind!=='fill');
  let y=top;
  items.forEach((q,i)=> {
    tile.starts[q.id]=tilePosition(column,y);
    y+=minima[i]+(!flexible.length?spare/items.length:q.kind!=='fill'?spare/flexible.length:0);
  });
}
export function insertTiledQuestion(project,selectedId,question,beforeId=null) {
  const list=project.subjective_questions,tile=project.web_tiling;
  const before=list.findIndex(q=>q.id===beforeId);
  const selected=list.findIndex(q=>q.id===selectedId);
  const at=before>=0?before:selected>=0?selected+1:list.length;
  const target=before>=0?list[before]:list[at-1];
  if(!target) { list.splice(at,0,question); project.web_tiling={version:1,reset:true}; return; }
  const start=structuredClone(tile.starts[target.id]), end=structuredClone(endOf(project,target.id));
  let split;
  if(question.kind==='fill' && target.kind==='fill') split=start;
  else if(before>=0) {
    const c=tileColumn(start), bottom=Math.min(tileGeometry(project,c).bottom,
      tileColumn(end)===c?end.y:Infinity);
    split=tilePosition(c,(start.y+bottom)/2);
    tile.starts[target.id]=split;
  } else {
    let c=tileColumn(end);
    if(end.y<=tileGeometry(project,c).top+.001) c--;
    const geometry=tileGeometry(project,c);
    // A whole last-page workspace splits left/right, not all earlier answer space.
    if(c%2===1 && tileColumn(start)<c && end.y===geometry.bottom)
      split=tilePosition(c,geometry.top);
    else {
      const top=tileColumn(start)===c?start.y:geometry.top;
      split=tilePosition(c,(top+(tileColumn(end)===c?end.y:geometry.bottom))/2);
    }
  }
  tile.starts[question.id]=before>=0?start:split;
  list.splice(at,0,question);
  refreshHeaders(project);
  // Fill questions are grouped before later non-fill sections.  Once a fill
  // group is edited, rebuild the automatic flow so the group can grow into
  // later columns/pages instead of forcing the user to manage a boundary.
  if(target.kind==='fill' && question.kind==='fill') {
    project.web_tiling={version:1};
    return;
  }
  const c=tileColumn(tile.starts[question.id]);
  const ownEnd=endOf(project,question.id);
  const previous=list[at-1];
  const needsSpace=(tileColumn(ownEnd)===c && ownEnd.y-tile.starts[question.id].y<tileMinimum(project,question.id)) ||
    (previous && tileColumn(tile.starts[previous.id])===c && tile.starts[question.id].y-tile.starts[previous.id].y<tileMinimum(project,previous.id));
  if(target.kind==='fill' && question.kind!=='fill' || needsSpace) {
    try {
      rebalanceColumn(project,c);
    } catch(error) {
      // Insertion has priority over preserving hand-tuned tile boundaries.
      // Rebuild the automatic flow so the fill group and following questions
      // are packed into later columns/pages instead of rejecting the add.
      if(question.kind==='fill' && target.kind==='fill') {
        project.web_tiling={version:1};
      } else throw error;
    }
  }
}
export function removeTiledQuestion(project,id) {
  const tile=project.web_tiling,list=project.subjective_questions;
  const i=list.findIndex(q=>q.id===id); if(i<0)return;
  const old=tile.starts[id], wasLast=i===list.length-1;
  list.splice(i,1); delete tile.starts[id];
  if(!list.length) {project.web_tiling={version:1}; return;}
  if(i===0) tile.starts[list[0].id]=old;
  if(wasLast) tile.end=fullPageEnd(project,tile.starts[list.at(-1).id].page);
}
export function reorderTiledQuestions(project,ordered) {
  if(ordered.some((q,i)=>q.kind!==project.subjective_questions[i].kind)) {
    project.subjective_questions=ordered;project.web_tiling={version:1,reset:true};return;
  }
  const tile=project.web_tiling;
  const starts=project.subjective_questions.map(q=>structuredClone(tile.starts[q.id]));
  ordered.forEach((q,i)=>tile.starts[q.id]=starts[i]);
  project.subjective_questions=ordered;
}

// Move the shared start of `nextId`, or the terminal boundary if nextId is null.
export function tiledDragPosition(project,nextId,column,rawY) {
  const tile=project.web_tiling,g=tileGeometry(project,column),list=project.subjective_questions;
  const i=nextId?list.findIndex(q=>q.id===nextId):list.length;
  const prior=list[i-1];
  if(!prior) throw new Error('第一题前不能产生空白区域。');
  const priorStart=tile.starts[prior.id], same=tileColumn(priorStart)===column;
  const leftMin=same?tileMinimum(project,prior.id):CONTINUATION_MIN_MM;
  const nextMin=nextId?tileMinimum(project,nextId):0;
  let y=Math.max(g.top,Math.min(g.bottom,rawY));
  let label='调整相邻题目的空间';
  // A fill group resizes as a unit, rather than expanding only its last question.
  let minimumY=same?priorStart.y+leftMin:g.top;
  if(prior.kind==='fill') {
    let first=i-1; while(first>0 && list[first-1].kind==='fill') first--;
    const groupStart=tile.starts[list[first].id];
    if(tileColumn(groupStart)===column)
      minimumY=groupStart.y+list.slice(first,i).reduce((n,q)=>n+tileMinimum(project,q.id),0);
  }
  if(y-g.top<Math.max(TILE_SNAP_MM,same?0:CONTINUATION_MIN_MM) && !same) {
    y=g.top; label=nextId?'已吸附栏首 · 收回上题续答区':'已吸附栏首 · 收回末尾续答区';
  } else if(y<minimumY) {
    y=minimumY; label='已达到前题的最小可用空间';
  } else if(!same && y-g.top<CONTINUATION_MIN_MM) y=g.top;
  if(g.bottom-y<Math.max(TILE_SNAP_MM,nextMin)) {
    y=g.bottom; label=nextId?'已吸附栏底 · 后题从下一栏开始':'已吸附栏底';
  }
  let position=tilePosition(column,Math.round(y*2)/2);
  if(nextId && Math.abs(y-g.bottom)<.001) {
    const next=tileGeometry(project,column+1);
    position=tilePosition(column+1,next.top);
  }
  if(!nextId && Math.abs(y-g.top)<.001) {
    const previous=tileGeometry(project,column-1);
    position=tilePosition(column-1,previous.bottom);
  }
  return {position,label,y};
}
export function applyTiledBoundary(project,nextId,position) {
  const tile=project.web_tiling;
  if(nextId) tile.starts[nextId]=structuredClone(position);
  else tile.end=structuredClone(position);
}
