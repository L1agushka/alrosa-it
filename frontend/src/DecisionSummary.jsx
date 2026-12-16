import { useEffect, useMemo, useRef, useState } from 'react';
import { apiFetch } from './api';
import { createPortal } from 'react-dom';
import Icon from './Icon';
import { groupTasks } from './preparation.mjs';
import { specificAction } from './Planning';
import { taskProgress } from './scenarioOptions.mjs';
import { softwareGroups, lookup } from './softwareGroups.mjs';
import './Decision.css';

export function RegisterSearch({rows,onPick,enabled}) {
  const modal=useRef(null);
  const [term,setTerm]=useState('');
  const results=useMemo(()=>lookup(rows,term),[rows,term]);
  useEffect(()=>{
    function key(e){
      if(enabled&&(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&!document.querySelector('dialog[open],[aria-modal=true]')){
        e.preventDefault();modal.current.showModal();
      }
    }
    document.addEventListener('keydown',key);
    return ()=>document.removeEventListener('keydown',key);
  },[enabled]);
  return <>
    <button className="nav-item" type="button" onClick={()=>modal.current.showModal()} title="Ctrl + K"><Icon name="search" className="nav-icon"/>Поиск в реестре</button>
    {createPortal(<dialog className="desk-lookup" ref={modal} aria-label="Поиск в реестре" onClose={()=>setTerm('')}>
      <form onSubmit={e=>e.preventDefault()}>
        <input className="search" autoFocus aria-label="Найти в реестре" placeholder="Номер ПК, сотрудник, отдел или программа" value={term} onChange={e=>setTerm(e.target.value)}/>
        <button type="button" className="icon-button" aria-label="Закрыть поиск" onClick={()=>modal.current.close()}><Icon name="close"/></button>
      </form>
      <p role="status">{results.length?'Найдено ПК · '+results.length+(results.length>50?' · показаны первые 50':''):'Совпадений нет. Проверьте номер или название.'}</p>
      {results.slice(0,50).map(row=><button className="lookup-row" key={row.id} onClick={()=>{modal.current.close();onPick(row);}}>
        <strong>{row.id} · {row.department}</strong><span>{row.wave}</span>
        {row.user!=='—'&&<span>{row.user}</span>}
      </button>)}
    </dialog>,document.body)}
  </>;
}

export function DecisionSummary({audit,rows,onPlan,onUpgrade,onAsk,onPick,editable}){
  const groups=useMemo(()=>softwareGroups(rows),[rows]);
  const [plan,setPlan]=useState(null);
  const [index,setIndex]=useState(0);
  const [forecast,setForecast]=useState(null);
  const selected=groups[index];
  const base='/api/v1/audit/history/'+audit.id;
  const hardware=rows.filter(r=>r.blockers.some(b=>/^(ОЗУ|CPU|Диск):/.test(b.text)));
  useEffect(()=>{
    let live=true;
    apiFetch(base+'/plan').then(async r=>{
      if(!r.ok)throw Error();
      const data=await r.json();
      const progress=taskProgress(groupTasks(rows,specificAction),data.tasks,new Date().toLocaleDateString('sv-SE'));
      if(live)setPlan('Просрочено задач · '+progress.late.length);
    }).catch(()=>{if(live)setPlan('Открыть план подготовки');});
    return ()=>{live=false;};
  },[base,rows]);
  useEffect(()=>{
    if(!editable||!selected)return;
    const ctrl=new AbortController();
    const {department,software}=selected;
    const timer=setTimeout(async()=>{
      try{
        const r=await apiFetch(base+'/software-impact',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({department,software}),signal:ctrl.signal});
        const data=await r.json();
        if(!r.ok)throw Error(data.error?.message||'Нет прогноза для этой проверки.');
        if(!ctrl.signal.aborted)setForecast({selected,gain:(data.after.ready??0)-(data.before.ready??0),data});
      }catch(e){if(!ctrl.signal.aborted)setForecast({selected,error:e.message});}
    },180);
    return ()=>{clearTimeout(timer);ctrl.abort();};
  },[base,selected,editable]);
  const current=forecast?.selected===selected?forecast:null;
  return <section className="decision-summary">
    <div className="decision-links">
      <button className="text-button" onClick={onPlan}>{plan||'План подготовки'}<Icon name="arrow"/></button>
      {editable&&hardware.length>0&&<button className="text-button" onClick={onUpgrade}>Обновить оборудование · {hardware.length} ПК<Icon name="arrow"/></button>}
    </div>
    {selected&&<div className="decision-software">
      <label>Какие программы задерживают переход
        <select className="search" value={index} onChange={e=>setIndex(Number(e.target.value))}>
          {groups.map((g,i)=><option key={i} value={i}>{g.software} · {g.department} · {g.ids.size} ПК</option>)}
        </select>
      </label>
      <div>
        {editable&&<strong role="status">{!current?'Считаем эффект…':current.error||
          (current.gain?'Первая волна вырастет на '+current.gain+' ПК':'Одной проверки ПО недостаточно для роста первой волны')}</strong>}
        <p>{selected.unknown?'Совместимость неизвестна. ':''}Прогноз предполагает совместимость выбранной версии. Другие требования остаются в силе.</p>
        <details><summary>Основание и рабочие места</summary>
          <p>Проверка №{audit.id} · {selected.department}</p>
          {[...selected.reasons].map(text=><p key={text}>{text}</p>)}
          {selected.variants.length>1&&<p>Похожие названия в реестре · {selected.variants.join(', ')}. Проверяются отдельно.</p>}
          <div className="decision-links">{[...selected.ids.keys()].slice(0,40).map(id=><button key={id} className="text-button" onClick={()=>onPick(selected.ids.get(id))}>{id}</button>)}</div>
          {selected.ids.size>40&&<p>Первые 40 ПК. Остальные доступны через поиск.</p>}
        </details>
        {editable&&<button className="text-button" onClick={()=>onAsk('Что можно использовать вместо '+selected.software+' в отделе «'+selected.department+'»? Проверь базу знаний, приведи источники и укажи, что ещё нужно подтвердить.')}>Найти аналог в документах</button>}
      </div>
    </div>}
  </section>;
}
