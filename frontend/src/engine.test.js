import { checkDocuments } from './assistant/documents.mjs';
import {test} from "node:test";
import assert from "node:assert/strict";
import {evaluate, defaultCriteria} from "./engine.js";

const ws = {id:"WS-1",ram:8,cores:4,disk:120,installed:["DemoCAD"],programs:1,compatible:1};
const config = overrides => ({...defaultCriteria,...overrides});
const rule = (status, pattern="democad", weight=0) => ({status,pattern,weight,software_name:pattern,note:"test",alternative:"test"});

test("hard software blocker applies even at zero weight", () => {
  const result=evaluate(ws,config(),[rule("blocker")],[]);
  assert.equal(result.wave,"Волна 3"); assert.equal(result.score,0);
});
test("local approved exception overrides the catalog blocker", () => {
  const result=evaluate({...ws,compatible:0},config(),[rule("native_ready")],[{software_name:"DemoCAD",is_blocker:true}]);
  assert.equal(result.wave,"Волна 1");
  assert.equal(result.compatible,1);
});
test("most specific local pattern wins", () => {
  assert.equal(evaluate(ws,config(),[rule("blocker","demo"),rule("native_ready","democad")],[]).wave,"Волна 1");
});
test("manual review applies even at zero weight", () => {
  assert.equal(evaluate(ws,config(),[rule("manual_check")],[]).wave,"Волна 2");
});
test("group thresholds change the result of identical hardware", () => {
  assert.equal(evaluate(ws,config({minRam:16}),[rule("native_ready")],[]).wave,"Волна 2");
  assert.equal(evaluate(ws,config(),[rule("native_ready")],[]).wave,"Волна 1");
});
test("unknown software is reviewed above the group gap threshold", () => {
  assert.equal(evaluate(ws,config(),[],[]).wave,"Волна 2");
  assert.equal(evaluate(ws,config({maxGap:100}),[],[]).wave,"Волна 1");
});
test("empty software inventory has zero gap", () => {
  assert.equal(evaluate({...ws,installed:[]},config(),[],[]).gap,0);
});
test("zero hardware values are never replaced with optimistic defaults", () => {
  const result=evaluate({...ws,ram:0},config(),[rule("native_ready")],[]);
  assert.equal(result.wave,"Волна 2"); assert.equal(result.score,30);
});
test("hardware criterion at critical weight blocks", () => {
  const result=evaluate({...ws,ram:0},config({weights:{...defaultCriteria.weights,ram:50}}),[rule("native_ready")],[]);
  assert.equal(result.wave,"Волна 3");
});

test('document picker accepts text, DOCX and PDF but keeps registries separate', () => {
  const files = ['a.md', 'b.TXT', 'c.PDF', 'd.docx'].map(name => ({name, size:32}));
  assert.equal(checkDocuments(files, [{id:'old'}]), '');
  assert.match(checkDocuments(files, [{id:'old'}, {id:'other'}]), /пяти/);
  assert.match(checkDocuments([{name:'audit.xlsx', size:12}], []), /отдельно/);
  assert.match(checkDocuments([{name:'scan.pdf', size:901*1024}], []), /900/);
  assert.match(checkDocuments([files[0], files[0]], []), /именем/);
});

import { mapServerWorkstations,groupTasks,compareTasks } from './preparation.mjs';
import { changedLimits,materialDate } from './assistant/documents.mjs';

test('Recheck keeps assignments only for continuing work and does not treat missing records as ready',()=>{
  const issue={text:'ОЗУ'};
  const row=id=>({id,department:'ИТ',status:'Частично',blockers:[issue]});
  const group=rows=>groupTasks(rows,x=>x.text);
  const groups=group([1,2,3,4,5,6].map(row));
  const key=groups[0].name;
  const plan={[key]:{owner:'ИТ',status:'Проверено',date:'2027-01-20'}};
  const rows=[row(1),{...row(2),status:'Готов',blockers:[]},{...row(3),department:'Другой отдел'},
    {...row(4),status:'Нет оценки'}, {...row(5),blockers:[{text:'Диск'}]}];
  const {results:[delta],transfer}=compareTasks({groups,plan},group(rows),rows);
  assert.deepEqual(delta.clear,[2]);
  assert.deepEqual(delta.remaining,[1]);
  assert.deepEqual(delta.changed,[5]);
  assert.deepEqual(delta.unknown,[3,4,6]);
  assert.deepEqual(transfer[key],{...plan[key],status:'К выполнению'});
  assert.deepEqual(compareTasks({groups,plan},group([row(7)]),[row(7)]).transfer,{});
});
test('Critical memory produces one hardware issue, 40 workstations stay addressable',()=>{
  const items=Array.from({length:40},(_,i)=>({workstation_ext_id:'PC-'+i,department:'Офис',
    assessment:{wave:3,status:'blocked',hardware_issues:['ОЗУ: 2 (требуется 4)'],blockers:[]}}));
  const mapped=mapServerWorkstations(items);
  assert.equal(mapped[0].blockers.length,1);
  assert.equal(mapped[0].blockers[0].type,'Оборудование');
  assert.equal(groupTasks(mapped,x=>x.text)[0].ids.size,40);
});
test('Document comparison matches only equivalent contexts with unambiguous quantities',()=>{
  const rows=(...lines)=>lines.map((value,i)=>({value,n:i+1}));
  assert.equal(changedLimits([rows('Офис ОЗУ 8 ГБ'),rows('Офис ОЗУ 16 ГБ')]).length,1);
  assert.equal(changedLimits([rows('Офис ОЗУ 8 ГБ'),rows('Инженеры ОЗУ 16 ГБ')]).length,0);
  assert.equal(changedLimits([rows('8 ГБ','16 ГБ'),rows('32 ГБ')]).length,0);
  assert.equal(materialDate('2026-12-16T00:00:00+00:00'),materialDate('2026-12-16T00:00:00Z'));
});

import { changeScenario, readinessDelta } from './scenarioOptions.mjs';

test('Changing scope cannot reuse a hidden software replacement', () => {
  const form = {department:'Office',software:'CAD',replacement:'NewCAD',ram:'16'};
  for (const [key,value] of [['department','IT'],['software',''],['software','Other']]) {
    const next=changeScenario(form,key,value);
    assert.equal(next.replacement,'');
    assert.equal(next.ram,'16');
    assert.equal(next.software,key==='department'?'':value);
  }
});

test('First-wave gains and losses are separate even when the total stays flat', () => {
  assert.deepEqual(readinessDelta([{before:2,after:1},{before:1,after:3},{before:1,after:1}]),{entered:1,left:1});
});

import { requirementImpact } from './assistant/documents.mjs';
import { affordable, variantView, taskProgress } from './scenarioOptions.mjs';

test('Budget compares net gains, respects kopecks and excludes simulated rule changes',()=>{
  const option=(price_kopecks,n,minimum_ram=null)=>variantView({options:{ram:16,minimum_ram},
    price_kopecks,count:10,before:[10,12,1],after:[10+n,12-n,1]});
  const options=[option(201,6),option(150,5),option(130,5),option(null,7),option(0,9,1),option(0,-1)];
  assert.equal(affordable(options,'20.09'),options[2]);
  assert.equal(affordable(options,'20.10'),options[0]);
  assert.equal(affordable(options,'12'),null);
});

test('Overdue excludes today, undated and completed tasks',()=>{
  const tasks=['a','b','c','d'].map(name=>({name}));
  const plan={a:{date:'2026-10-04'},b:{date:'2026-10-05'},c:{date:'2026-10-04',status:'Проверено'}};
  assert.deepEqual(taskProgress(tasks,plan,'2026-10-05'),{done:1,late:[tasks[0]]});
});

test('Only explicit minima and matching PCs contribute to policy differences',()=>{
  const rows=[2,4,8,16].map(ram_gb=>({ram_gb,department:'Офис',workstation_ext_id:'A'+ram_gb}));
  rows.push({department:'ИТ',ram_gb:4,workstation_ext_id:'B'});
  const side=value=>[{value,n:1}];
  const first=side('Офис: ОЗУ не менее 4 ГБ');
  const last=side('Офис — оперативная память минимум 8 ГБ');
  assert.deepEqual(requirementImpact([first,last],rows)[0].ids,['A4']);
  assert.equal(requirementImpact([last,first],rows)[0].raised,false);
  assert.deepEqual(requirementImpact([first,side('Офис: ОЗУ до 8 ГБ')],rows),[]);
  assert.deepEqual(requirementImpact([[...first,...first],last],rows),[]);
});

import { budgetHint } from './scenarioOptions.mjs';

test('Budget shortcut uses only one explicit ruble amount',()=>{
  assert.equal(budgetHint('Бюджет 150 тысяч рублей'),150000);
  assert.equal(budgetHint('Как увеличить первую волну за 125 000 ₽?'),125000);
  assert.equal(budgetHint('Бюджет от 20 тыс. руб. до 30 тыс. руб.'),null);
  assert.equal(budgetHint('Проверь DEMO-002'),null);
});

test('Saved hardware scenarios participate at their full price in rubles',()=>{
  const v=variantView({options:{upgrade:{scope:'budget',budget:8000}},upgrade_cost:6000,
    before:[16,24,8],after:[18,22,8],count:2});
  assert.equal(affordable([v],'5999'),null);
  assert.equal(affordable([v],'6000'),v);
});

import { lookup, softwareGroups } from './softwareGroups.mjs';

test('Group software aliases without mixing exact versions, departments or counting PCs twice',()=>{
  const machine={id:'A',department:'Офис',user:'Пётр',installed:['CAD 2024','CAD 2025'],
    blockers:[{type:'ПО',text:'CAD 2024 · Уточнить совместимость'},{type:'ПО',text:'CAD 2024 · Проверить'}]};
  const rows=[machine,{...machine,id:'B',department:'ИТ'}];
  const groups=softwareGroups(rows);
  assert.equal(groups.length,2);
  assert.equal(groups[0].ids.size,1);
  assert.equal(groups[0].unknown,true);
  assert.deepEqual(groups[0].variants,['CAD 2024','CAD 2025']);
  assert.equal(lookup(rows,'петр').length,2);
  assert.equal(lookup(rows,'cad  2024').length,2);
  assert.equal(lookup(rows,'офис').length,1);
});
