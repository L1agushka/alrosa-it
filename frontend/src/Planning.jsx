import { changeScenario, readinessDelta, variantView, affordable, taskProgress } from './scenarioOptions.mjs';
import { useEffect, useMemo, useState } from 'react';
import { mapServerWorkstations, groupTasks, compareTasks } from './preparation.mjs';
import { apiFetch } from './api';
import { download } from './engine';
import { recommendedAction } from './DepartmentReport';

const labels = ['Можно переходить', 'Нужна подготовка', 'Есть блокировки', 'Без оценки'];

const money = value => new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2}).format(value);

export function specificAction(issue) {
  const advice=recommendedAction(issue);
  if(issue.type!=='ПО'||!issue.text||issue.text.includes('Список ПО отсутствует'))return advice;
  return issue.text.split(' · ')[0]+' — '+advice.charAt(0).toLowerCase()+advice.slice(1);
}

function reasons(rows) {
  const counts = new Map();
  for (const row of rows) for (const action of new Set(row.blockers.map(specificAction))) {
    counts.set(action,(counts.get(action)||0)+1);
  }
  return [...counts].sort((a,b)=>b[1]-a[1]);
}

export function WaveActions({waves}) {
  return waves.map(([name,rows],i) => rows.length > 0 && <section className="wave-action" key={name}>
    <h3>{i===3 ? labels[i] : name} · {rows.length}</h3>
    {i===0 ? <p>Подтвердите рабочие сценарии, печать и доступ к сервисам перед переходом.</p> :
      i===3 ? <p>Проверьте исходные данные и повторите оценку.</p> :
      <ul>{reasons(rows).map(([action,count])=><li key={action}>{action} <strong>Затронуто ПК — {count}</strong></li>)}</ul>}
  </section>);
}

export function Waves({waves,onPick,exportReport,onPlan}) {
  const [q,setQ] = useState('');
  const [dept,setDept] = useState('');
  const [tab,setTab] = useState(0);
  const [table,setTable] = useState(false);
  const [expanded,setExpanded] = useState({});
  const visibleLimit = table ? 40 : 60;
  const all = waves.flatMap(([,items])=>items);
  const groups = waves.map(([name,items])=>[name,items.filter(r=>(!dept||r.department===dept)&&
    [r.id,r.user,r.department].some(t=>t.toLowerCase().includes(q.trim().toLowerCase())))]);
  const total = groups.reduce((n,[,items])=>n+items.length,0);
  return <>
    <div className="planning-tools">
      <input className="search" aria-label="Поиск по волнам" placeholder="Поиск по ПК" value={q} onChange={e=>setQ(e.target.value)}/>
      <select className="search" aria-label="Подразделение" value={dept} onChange={e=>setDept(e.target.value)}>
        <option value="">Все отделы</option>{[...new Set(all.map(r=>r.department))].sort().map(d=><option key={d}>{d}</option>)}
      </select>
      <button className="ghost-btn" onClick={()=>setTable(!table)}>{table?'Компактно':'Таблица'}</button>
      <button className="ghost-btn" onClick={onPlan}>План подготовки</button>
    </div>
    <div className="wave-tabs">{groups.map(([name,list],i)=>(i!==3||waves[3][1].length>0)&&<button key={name} aria-pressed={tab===i} onClick={()=>setTab(i)}>{i===3?'Без оценки':name} · {list.length}</button>)}</div>
    {!total && <p role="status">{all.length?'Нет совпадений. Измените фильтры.':'Загрузите реестр в разделе «Рабочие места».'}</p>}
    <section className={'wave-cols'+(table?' table-waves':'')}>{groups.map(([name,list],i)=>(i!==3||waves[3][1].length>0)&&
      <div className={'panel'+(tab===i?' chosen':'')} key={name}>
        <div className="panel-header"><div><h3>{i===3?'Без оценки':name}</h3><p>{labels[i]}</p></div>
        <button className="text-button" disabled={!list.length} onClick={()=>exportReport(list,i+1)} aria-label={'Скачать CSV · '+name}>CSV</button></div>
        <p><b>{list.length} ПК</b>{total>0 && ' · '+Math.round(100*list.length/total)+'% выборки'}</p>
        <div className={table?'wave-list':'chips'}>{list.slice(0,expanded[i] ? list.length : visibleLimit).map(r=>
          <button type="button" key={r.id} className={table?'wave-record':'mini '+['ok','warn','bad','warn'][i]} onClick={()=>onPick(r)}>
            {r.id}{table&&<><span>{r.department}</span><span>{r.blockers.map(b=>b.text).join(' · ')||'Замечаний нет'}</span></>}
          </button>)}</div>
        {list.length>visibleLimit&&<button className="text-button" onClick={()=>setExpanded({...expanded,[i]:!expanded[i]})}>{expanded[i]?'Свернуть':'Показать все · '+list.length}</button>}
        {list.length>0 && <p className="wave-advice">{reasons(list)[0]?.[0] || (i===0?'Проверьте рабочие сценарии.':'Повторите проверку.')}</p>}
      </div>)}</section>
  </>;
}

export function Scenarios({audit,rows,onSaved,onPick,onUpgrade}) {
  const [form,setForm]=useState({department:'',ram:'',minimum_ram:'',software:'',replacement:''});
  const [preview,setPreview]=useState(null);
  const [variants,setVariants]=useState([]);
  const [budget,setBudget]=useState('');
  const [loading,setLoading]=useState(true);
  const best=affordable(variants,budget);
  const shelf='/api/v1/audit/history/'+audit.id+'/scenarios';
  useEffect(()=>{
    let live=true;
    apiFetch(shelf).then(async response=>{
      if(!response.ok)throw Error();
      const data=await response.json();
      if(live)setVariants(data.map(variantView));
    }).catch(()=>{if(live)setError('Не удалось загрузить расчёты. Можно рассчитать новый вариант.');})
      .finally(()=>{if(live)setLoading(false);});
    return ()=>{live=false;};
  },[shelf]);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const [price,setPrice]=useState('');
  const [saved,setSaved]=useState(null);
  const subset=rows.filter(r=>!form.department||r.department===form.department);
  const apps=[...new Set(subset.flatMap(r=>r.installed))].sort();
  const machine = useMemo(()=>new Map(rows.map(r=>[r.id,r])),[rows]);
  function field(key) {
    return {value:form[key],onChange:e=>{
      setForm(changeScenario(form,key,e.target.value));
      setPreview(null);setError('');
    }};
  }
  async function run(confirm, options=form, cost=price) {
    if(busy)return;
    if(!confirm) setPreview(null);
    setBusy(true);setError('');
    try {
      const command={};
      for(const [key,val] of Object.entries(options)) if(val.trim())command[key]=['ram','minimum_ram'].includes(key)?Number(val):val.trim();
      if(command.software && (!command.replacement || command.replacement.toLowerCase()===command.software.toLowerCase()))
        throw Error('Укажите другую программу для замены.');
      if(confirm)command.confirm=preview.fingerprint;
      const res=await apiFetch('/api/v1/audit/history/'+audit.id+'/scenario',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(command)});
      const data=await res.json();
      if(res.status===409) setPreview(null);
      if(!res.ok)throw Error(data.error?.message||'Проверьте параметры сценария.');
      if(data.saved_id){setSaved(data.saved_id);await onSaved(data.saved_id);}
      else {
        setPreview(data);
        const savedList=await apiFetch(shelf,{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({options:command,price_kopecks:cost?Math.round(Number(cost)*100):null})});
        if(!savedList.ok)throw Error('Прогноз готов, но сохранить вариант для сравнения не удалось.');
        setVariants((await savedList.json()).map(variantView));
      }
    }catch(e){setError(e.message);}finally{setBusy(false);}
  }
  const {entered,left}=readinessDelta(preview?.changes??[]);
  return <section className="scenario">
    <h2>Что изменится после подготовки</h2>
    <p>Проверка №{audit.id}. Оба варианта рассчитаны по действующим правилам. До подтверждения реестр останется прежним.</p>
    <form onSubmit={e=>{e.preventDefault();run(false);}}>
      <fieldset disabled={busy||!!saved} className="scenario-fields">
        <label>Подразделение<select {...field('department')}><option value="">Весь реестр</option>{[...new Set(rows.map(r=>r.department))].sort().map(d=><option key={d}>{d}</option>)}</select></label>
        <label>Увеличить ОЗУ до, ГБ<input type="number" min="1" max="1048576" placeholder="Без изменений" {...field('ram')}/></label>
        <label>Минимум ОЗУ по правилам, ГБ<input type="number" min="1" max="1048576" placeholder="Только для прогноза" {...field('minimum_ram')}/></label>
        <label>Заменить программу<select {...field('software')}><option value="">Без замены</option>{apps.map(a=><option key={a}>{a}</option>)}</select></label>
        <label>Новая программа<input placeholder={form.software?"Название аналога":"Выберите программу"} required={!!form.software} disabled={!form.software} maxLength={255} {...field('replacement')}/></label>
        <label>Расходы на один изменённый ПК, ₽<input type="number" min="0" max="1000000000" step="0.01" placeholder="Не указаны" value={price} onChange={e=>{setPrice(e.target.value);setPreview(null);}}/></label>
      </fieldset>
      <button className="primary-btn" disabled={loading||busy||!!saved||!(form.software||form.ram||form.minimum_ram)}>{busy?'Пересчитываем…':'Рассчитать сценарий'}</button>
    </form>
    {error && <p role="alert">{error}</p>}
    {loading && <p role="status">Обновляем расчёты…</p>}
    {variants.length>0 && <section><h3>Сравнение вариантов</h3>
      <p>Храним пять последних вариантов этой проверки. В пределах бюджета выбираем наибольший прирост первой волны, при равенстве — меньшие расходы.</p>
      <label className="scenario-budget">Бюджет на все ПК, ₽
        <input type="number" min="0" step="0.01" placeholder="Введите сумму" value={budget} onChange={e=>setBudget(e.target.value)}/>
      </label>
      {budget && <p role="status">{best?
        <><strong>{best.label}</strong> · Прирост первой волны на {best.gain} ПК за {money(best.total/100)} ₽.</>:
        'Среди вариантов с указанной ценой и прежними требованиями нет прироста в пределах бюджета.'}</p>}
      {variants.map(v=><button key={JSON.stringify(v.upgrade??v.form)} disabled={busy||!!saved} className="wave-record" onClick={()=>{if(v.upgrade)return onUpgrade(v.upgrade);setForm(v.form);setPrice(v.price);run(false,v.form,v.price);}}>
        <span>{v.label}</span><span>Готовы {v.before[0]} → {v.after[0]}</span>
        <span>{v.count} ПК с изменениями {v.total!==null?' · '+money(v.total/100)+' ₽':''}</span></button>)}
    </section>}
    {preview && <section aria-live="polite"><h3>{preview.changes.length ? 'Первая волна' : 'Сценарий ничего не меняет'}</h3>
      {preview.changes.length>0 && <p>Войдут {entered} · Выйдут {left} · Всего после пересчёта {preview.after[0]}</p>}
      <p>Изменения затронут {preview.changes.length} из {rows.length} ПК.{price&&!form.minimum_ram&&' Оценка расходов — '+money(price*preview.changes.length)+' ₽.'}</p>
      <div className="scenario-stats">{preview.before.map((n,i)=><span key={i}>{labels[i]} <strong>{n} → {preview.after[i]}</strong></span>)}</div>
      {preview.changes.length>0 && <details><summary>Изменения и оставшиеся ограничения</summary>
        {preview.changes.map(r=><button type="button" key={r.id} className="wave-record" onClick={()=>onPick(machine.get(r.id))}>{r.id}<span>Волна {r.before} → {r.after}</span><span>{r.reasons.join(' · ')||'Замечаний нет'}</span></button>)}
      </details>}
      {form.minimum_ram?<p>Изменение требований используется только для прогноза. Сохранить требования можно в критериях групп.</p>:
        preview.changes.length>0&&<details><summary>Сохранить после фактической модернизации</summary><p>Создадим новую проверку с изменёнными характеристиками. Исходная проверка сохранится.</p>
          <button className="primary-btn" disabled={busy||!!saved} onClick={()=>run(true)}>Подтвердить и создать проверку</button></details>}
    </section>}
  </section>;
}

// Serialize writes even when the user immediately changes tabs within the app.
const pendingPlans=new Map();
function planStore(key,id){
  const url='/api/v1/audit/history/'+id+'/plan';
  let revision=0,timer,writing=false,loaded=false;
  const store={
    tasks:{},state:'loading',listener:null,
    notify(state){store.state=state;store.listener?.();},
    reset(){loaded=false;store.tasks={};store.notify('loading');},
    async load(){
      if(loaded){store.listener?.();return;}
      loaded=true;
      try{
        await pendingPlans.get(key);
        const response=await apiFetch(url,{cache:'no-store'});
        if(!response.ok)throw Error();
        const data=await response.json();
        revision=data.revision;
        store.tasks=data.tasks;
        let draft;
        try{draft=JSON.parse(sessionStorage.getItem(key));}catch{/* storage unavailable */}
        if(draft&&data.editable){
          store.tasks=draft.tasks??draft;
          if((draft.revision??0)!==revision){store.notify('conflict');return;}
          store.retry();
        }else store.notify(data.editable?'saved':'readonly');
      }catch{store.notify('error');}
    },
    update(name,field,value){
      store.tasks={...store.tasks,[name]:{...store.tasks[name],[field]:value}};
      store.backup();
      store.notify('saving');
      clearTimeout(timer);
      timer=setTimeout(store.flush,350);
    },
    carry(entries){
      store.tasks={...entries,...store.tasks};
      store.backup();
      store.retry();
    },
    backup(){try{sessionStorage.setItem(key,JSON.stringify({revision,tasks:store.tasks}));}catch{/* best effort */}},
    retry(){store.notify('saving');store.flush();},
    flush(){
      clearTimeout(timer);
      if(writing||store.state!=='saving')return;
      writing=true;
      const write=async()=>{
        try{
          while(store.state==='saving'){
            const tasks=store.tasks;
            const res=await apiFetch(url,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision,tasks})});
            if(res.status===409){store.notify('conflict');return;}
            if(!res.ok)throw Error();
            revision=(await res.json()).revision;
            if(tasks===store.tasks){
              try{sessionStorage.removeItem(key);}catch{/* storage unavailable */}
              store.notify('saved');
            }else store.backup();
          }
        }catch{store.notify('failed');}
        finally{writing=false;pendingPlans.delete(key);}
      };
      pendingPlans.set(key,write());
    }
  };
  return store;
}

function Results({source,rows,tasks,plan,store,state}){
  const [previous,setPrevious]=useState(null);
  const [retry,refresh]=useState(0);
  useEffect(()=>{
    const ctrl=new AbortController();
    const base='/api/v1/audit/history/'+source;
    async function read(path){
      const res=await apiFetch(path,{signal:ctrl.signal,cache:'no-store'});
      if(!res.ok)throw Error();
      return res.json();
    }
    Promise.all([read(base),read(base+'/plan')]).then(([prior,data])=>{
      if(!ctrl.signal.aborted)setPrevious({plan:data.tasks,groups:groupTasks(mapServerWorkstations(prior.workstations),specificAction)});
    }).catch(()=>{if(!ctrl.signal.aborted)setPrevious({failed:true});});
    return ()=>ctrl.abort();
  },[source,retry]);
  const diff=useMemo(()=>previous?.groups?compareTasks(previous,tasks,rows):null,[previous,tasks,rows]);
  if(!previous)return <p role="status">Сопоставляем задачи с предыдущей проверкой…</p>;
  if(previous.failed)return <p>Сравнение с №{source} недоступно. <button className="text-button" onClick={()=>{setPrevious(null);refresh(retry+1);}}>Повторить</button></p>;
  if(!diff.results.length)return <p>В проверке №{source} замечаний не было.</p>;
  const count=Object.keys(diff.transfer).filter(name=>!plan[name]).length;
  return <section className="prep-task">
    <h3>Что изменилось с проверки №{source}</h3>
    <p>Задач со статусом «Проверено» в прошлом плане — {previous.groups.filter(t=>previous.plan[t.name]?.status==='Проверено').length} из {previous.groups.length}.
      Задач, по которым все ПК готовы, — {diff.results.filter(t=>t.clear.length===t.ids.size).length} из {diff.results.length}.</p>
    {diff.results.map(task=><details key={task.name}>
      <summary>{task.dept} · {task.action} Замечание осталось на {task.remaining.length} из {task.ids.size} ПК{task.unknown.length>0&&" · без сравнения "+task.unknown.length}</summary>
      {task.before?.owner&&<p>Ответственный в исходном плане — {task.before.owner}</p>}
      {[[task.remaining,'Замечание осталось'],[task.clear,'Готовы по правилам'],[task.changed,'Прежней задачи нет, остались другие требования'],[task.unknown,'Нет оценки, сменился отдел или ПК отсутствует']].map(([ids,label])=>ids.length?<p key={label}>{label} — {ids.join(', ')}</p>:null)}
    </details>)}
    {count>0&&state==='saved'&&<>
      <p>Для совпадающих задач можно сохранить ответственных, сроки и критерии. Задачи со статусом «Проверено» снова потребуют проверки. Задачи с собственными назначениями останутся без изменений.</p>
      <button className="ghost-btn" onClick={()=>store.carry(diff.transfer)}>Перенести назначения ({count})</button>
    </>}
  </section>;
}

export function Preparation({rows,audit,owner,onRecheck,rechecking}) {
  const key='preparation:'+owner+':'+audit.id;
  const [plan,setPlan]=useState({});
  const [state,setState]=useState('loading');
  const [attempt,reload]=useState(0);
  const store=useMemo(()=>planStore(key,audit.id),[key,audit.id]);
  useEffect(()=>{
    const show=()=>{setPlan(store.tasks);setState(store.state);};
    store.listener=show;
    store.load();
    const warn=e=>{if(['saving','conflict','failed'].includes(store.state)){e.preventDefault();e.returnValue=true;}};
    window.addEventListener('beforeunload',warn);
    return ()=>{store.listener=null;store.flush();window.removeEventListener('beforeunload',warn);};
  },[store,attempt]);
  const [calendar,setCalendar]=useState(false);
  const tasks=useMemo(()=>groupTasks(rows,specificAction),[rows]);
  const [onlyLate,setOnlyLate]=useState(false);
  const today=new Date().toLocaleDateString('sv-SE');
  const {done,late}=taskProgress(tasks,plan,today);
  const ordered = calendar ? [...tasks].sort((a,b)=>(plan[a.name]?.date||'9999').localeCompare(plan[b.name]?.date||'9999')) : tasks;
  function update(name,field,value){
    store.update(name,field,value);
  }
  function saveCalendar(){
    const escape=text=>text.replaceAll('\\','\\\\').replaceAll(';','\\;').replaceAll(',','\\,').replace(/\r?\n/g,'\\n');
    const stamp=new Date().toISOString().replaceAll(/[-:]/g,'').split('.')[0]+'Z';
    const events=tasks.flatMap((task,index)=>{
      const entry=plan[task.name];
      if(!entry?.date)return [];
      return ['BEGIN:VEVENT','UID:desk-'+owner+'-'+audit.id+'-'+index+'@migration-desk','DTSTAMP:'+stamp,
        'DTSTART;VALUE=DATE:'+entry.date.replaceAll('-',''),'SUMMARY:'+escape(task.dept+' · '+task.action),
        'DESCRIPTION:'+escape([entry.owner,entry.status,entry.criteria,...task.ids].filter(Boolean).join(' · ')),'END:VEVENT'];
    });
    download('plan-'+audit.id+'.ics',['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Migration Desk//Plan//RU',...events,'END:VCALENDAR',''].join('\r\n'),'text/calendar;charset=utf-8');
  }
  function save(){
    download('plan-'+audit.id+'.txt',['План подготовки · проверка №'+audit.id,...ordered.map(t=>[t.dept,t.action,
      plan[t.name]?.owner||'Назначить ответственного',plan[t.name]?.date||'Без срока',plan[t.name]?.criteria||'Замечание снято при повторной проверке',plan[t.name]?.status||'К выполнению',
      [...t.ids].join(', ')].join(' · '))].join('\n'),'text/plain;charset=utf-8');
  }
  return <section className="preparation">
    <div className="planning-tools"><h2>Задачи по проверке №{audit.id}</h2><button className="ghost-btn" aria-pressed={calendar} onClick={()=>setCalendar(!calendar)}>{calendar?"По числу ПК":"По срокам"}</button>{ordered.some(t=>plan[t.name]?.date)&&<button className="ghost-btn" onClick={saveCalendar}>В календарь · ICS</button>}<button className="ghost-btn" disabled={['loading','error'].includes(state)} onClick={save}>Скачать план</button></div>
    <p role="status">{{saved:'План сохранён на сервере',saving:'Сохраняем изменения…',readonly:'Только просмотр',loading:'Загружаем план…',
      conflict:'План уже изменён. Скачайте свой вариант перед загрузкой серверной версии.',
      failed:'Не удалось сохранить план. Ваши правки остались в этой вкладке.',error:'Не удалось загрузить план.'}[state]}</p>
    {state==='failed'&&<button className="ghost-btn" onClick={()=>store.retry()}>Сохранить ещё раз</button>}
    {['conflict','error'].includes(state)&&<button className="ghost-btn" onClick={()=>{try{sessionStorage.removeItem(key);}catch{/* storage unavailable */}store.reset();reload(n=>n+1);}}>Загрузить с сервера</button>}
    {['loading','error'].includes(state)?null:<>
    <p>Статус задачи не меняет волну. Повторная проверка создаст снимок по текущим правилам с теми же характеристиками ПК.</p>
    {onRecheck&&<button className="ghost-btn" disabled={state!=='saved'||rechecking} onClick={onRecheck}>{rechecking?'Проверяем…':'Повторить проверку'}</button>}
    {audit.source&&!audit.shared&&<Results source={audit.source} rows={rows} tasks={tasks} store={store} state={state} plan={plan}/>}
    {!tasks.length&&<p>Замечаний нет. Подтвердите рабочие сценарии с сотрудниками.</p>}
    {tasks.length>0&&<div className="task-progress">
      <strong>Проверено {done} из {tasks.length}</strong>
      <progress value={done} max={tasks.length} aria-label="Выполнение плана"/>
      <button type="button" className="ghost-btn" aria-pressed={onlyLate} onClick={()=>setOnlyLate(!onlyLate)}>
        {onlyLate?'Все задачи':'Просрочено · '+late.length}
      </button>
    </div>}
    {onlyLate&&!late.length&&<p>Просроченных задач нет.</p>}
    {ordered.filter(t=>!onlyLate||late.includes(t)).map(t=><section className="prep-task" key={t.name}>
      {calendar&&<strong>{plan[t.name]?.date?new Date(plan[t.name].date+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'long',year:'numeric'}):'Без срока'}</strong>}
      <h3>{t.dept} · {t.ids.size} ПК</h3>
      {late.includes(t)&&<strong className="late-task">Просрочено с {plan[t.name].date.split('-').reverse().join('.')}</strong>}<p>{t.action}</p>
      <fieldset style={{border:0,padding:0,margin:0,minWidth:0}} disabled={!["saved","saving"].includes(state)} className="scenario-fields">
        <label>Ответственный<input maxLength={100} value={plan[t.name]?.owner||''} onChange={e=>update(t.name,'owner',e.target.value)}/></label>
        <label>Срок<input type="date" value={plan[t.name]?.date||''} onChange={e=>update(t.name,'date',e.target.value)}/></label>
        <label>Статус<select value={plan[t.name]?.status||'К выполнению'} onChange={e=>update(t.name,'status',e.target.value)}>{['К выполнению','В работе','Ждёт проверки','Проверено'].map(s=><option key={s}>{s}</option>)}</select></label>
        <label className="task-check">Критерий приёмки<input maxLength={280} value={plan[t.name]?.criteria??'Замечание снято при повторной проверке'} onChange={e=>update(t.name,'criteria',e.target.value)}/></label>
      </fieldset><details><summary>Рабочие места</summary>{[...t.ids].join(', ')}</details>
    </section>)}
    </>}
  </section>;
}
