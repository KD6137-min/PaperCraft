import fs from 'node:fs';
import {moveTiledQuestion,moveTiledFillGroup,addTiledPage,insertTiledQuestion,removeTiledQuestion,tiledDragPosition,applyTiledBoundary} from '../web/static/tiled-editor.js';
const {project,operation,id,action,column,y,question}=JSON.parse(fs.readFileSync(0,'utf8'));
if(operation==='move')moveTiledQuestion(project,id,action);
if(operation==='move-fill-page')moveTiledFillGroup(project,id,action);
if(operation==='add-page')addTiledPage(project);
if(operation==='insert')insertTiledQuestion(project,id,question);
if(operation==='delete')removeTiledQuestion(project,id);
if(operation==='drag') {const change=tiledDragPosition(project,id,column,y);applyTiledBoundary(project,id,change.position);}
process.stdout.write(JSON.stringify(project));
