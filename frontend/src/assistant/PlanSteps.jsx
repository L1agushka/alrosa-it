import { randomId } from './requestId';

const stateLabels = { planned:'Запланировано', working:'В работе', done:'Выполнено' };
const examples = ['Проверить программы и оборудование', 'Испытать рабочие сценарии на тестовом месте', 'Подготовить очереди перехода', 'Подтвердить результат после перехода'];
const newStep = title => ({ id:randomId(), title, owner:'', criteria:'', status:'planned' });

function addXml(doc, parent, name, attrs) {
  const node = doc.createElement(name);
  for (const [key,value] of Object.entries(attrs)) node.setAttribute(key, value);
  parent.appendChild(node);
  return node;
}

function downloadDiagram(version) {
  const doc = document.implementation.createDocument(null,'mxfile');
  const diagram = addXml(doc,doc.documentElement,'diagram',{name:`План · версия ${version.revision}`});
  const graph = addXml(doc,diagram,'mxGraphModel',{page:'1',pageWidth:'794',pageHeight:'1123'});
  const root = addXml(doc,graph,'root',{});
  addXml(doc,root,'mxCell',{id:'0'});
  addXml(doc,root,'mxCell',{id:'1',parent:'0'});
  version.conditions.steps.forEach((step,index) => {
    const id = `step-${index+1}`;
    const value = [`${index+1}. ${step.title}`, stateLabels[step.status], step.owner && `Ответственный: ${step.owner}`, step.criteria && `Критерий завершения: ${step.criteria}`].filter(Boolean).join('\n');
    const cell = addXml(doc,root,'mxCell',{id,parent:'1',value,vertex:'1',style:'rounded=1;whiteSpace=wrap;html=0;fillColor=#F3F7F5;strokeColor=#69887C;fontColor=#192622;spacing=12;align=left;'});
    addXml(doc,cell,'mxGeometry',{x:45,y:40+index*192,width:600,height:148,as:'geometry'});
    if (index) {
      const edge = addXml(doc,root,'mxCell',{id:`arrow-${index}`,parent:'1',edge:'1',source:`step-${index}`,target:id,style:'endArrow=classic;strokeColor=#69887C;'});
      addXml(doc,edge,'mxGeometry',{relative:'1',as:'geometry'});
    }
  });
  const url=URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(doc)],{type:'application/xml'}));
  const link=document.createElement('a');link.href=url;link.download=`migration-plan-v${version.revision}.drawio`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}

function printPlan(version) {
  const page = window.open('', '_blank');
  if (!page) return false;
  page.opener = null;
  const doc=page.document;
  doc.title=`План миграции · версия ${version.revision}`;
  const style=doc.createElement('style');style.textContent='@page{size:A4;margin:16mm}body{font:14px/1.5 system-ui;color:#1e2825;margin:20px auto;max-width:700px;padding:12px}h1{font-size:27px}li{break-inside:avoid;padding:8px 0}p{margin:4px 0}.print{margin-top:16px}@media print{.print{display:none}}';doc.head.append(style);
  const add=(parent,tag,text)=>{const element=doc.createElement(tag);element.textContent=text;parent.append(element);return element;};
  add(doc.body,'h1','План миграции');add(doc.body,'p',`Версия ${version.revision} · ${version.audit_id ? `проверка №${version.audit_id}`:'без реестра'}`);
  const list=doc.body.appendChild(doc.createElement('ol'));
  version.conditions.steps.forEach(step=>{const item=list.appendChild(doc.createElement('li'));add(item,'strong',step.title);add(item,'p',stateLabels[step.status]);if(step.owner)add(item,'p',`Ответственный: ${step.owner}`);if(step.criteria)add(item,'p',`Критерий завершения: ${step.criteria}`);});
  const button=add(doc.body,'button','Печать / сохранить PDF');button.className='print';button.onclick=()=>page.print();
  page.focus();return true;
}

export default function PlanSteps({ steps, update, readonly, saved, suggestedSteps = [] }) {
  const edit=(id,field,value)=>update(steps.map(item=>item.id===id?{...item,[field]:value}:item));
  const move=(index,distance)=>{const copy=[...steps];[copy[index],copy[index+distance]]=[copy[index+distance],copy[index]];update(copy);};
  const canExport = Boolean(saved?.conditions.steps?.length);
  return <section className="plan-steps" aria-label="Конструктор плана">
    <h3>Шаги миграции</h3>
    {!steps.length && <p className="muted">Добавьте шаги, ответственных и критерии завершения.</p>}
    {steps.map((step,index)=><details className="plan-step" key={step.id}>
      <summary><strong>{index+1}. {step.title || 'Новый шаг'}</strong><span>{stateLabels[step.status]}{step.owner ? ` · ${step.owner}` : ''}</span></summary>
      <fieldset aria-label={`Шаг ${index+1}`} disabled={readonly}>
      <label>Действие <input maxLength={120} value={step.title} onChange={e=>edit(step.id,'title',e.target.value)}/></label>
      <label>Ответственный <input maxLength={100} value={step.owner} onChange={e=>edit(step.id,'owner',e.target.value)} placeholder="Имя или роль"/></label>
      <label>Критерий завершения <textarea rows={2} maxLength={280} value={step.criteria} onChange={e=>edit(step.id,'criteria',e.target.value)}/></label>
      <label>Состояние <select value={step.status} onChange={e=>edit(step.id,'status',e.target.value)}>{Object.entries(stateLabels).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>
      {!readonly&&<div className="conditions-actions"><button className="ghost-btn" type="button" disabled={!index} onClick={()=>move(index,-1)}>Выше</button><button className="ghost-btn" type="button" disabled={index===steps.length-1} onClick={()=>move(index,1)}>Ниже</button><button className="text-button" type="button" onClick={()=>update(steps.filter(item=>item.id!==step.id))}>Удалить шаг</button></div>}
    </fieldset></details>)}
    <div className="conditions-actions">
      {!readonly&&<button type="button" className="ghost-btn" disabled={steps.length>=20} onClick={()=>update([...steps,newStep('Новый шаг')])}>Добавить шаг</button>}
      {!readonly&&!steps.length&&<button type="button" className="ghost-btn" onClick={()=>update(examples.map(newStep))}>Добавить типовые шаги</button>}
      {!readonly&&suggestedSteps.length>0&&steps.length<20&&<button type="button" className="ghost-btn" onClick={()=>update([...steps,...suggestedSteps.filter(title=>title.trim()&&!steps.some(step=>step.title===title.slice(0,120))).slice(0,20-steps.length).map(title=>newStep(title.slice(0,120)))])}>Добавить шаги из ответа</button>}
      {canExport&&<><button type="button" className="ghost-btn" onClick={()=>downloadDiagram(saved)}>Шаги в draw.io</button><button type="button" className="ghost-btn" onClick={()=>{if(!printPlan(saved)) window.alert('Разрешите открыть вкладку для печати.');}}>Печать / PDF</button></>}
    </div>
  </section>;
}
