import { useEffect, useMemo, useState } from 'react';
import { apiFetch } from './api';
import './Upgrade.css';

const parts = [['ram','Память, ГБ'],['cores','Ядра CPU'],['disk','Диск, ГБ']];
const rates = {ram:3000,cores:8000,disk:4000};
const rub = value => value.toLocaleString('ru-RU')+' ₽';
const wave = ['','Готово','Нужна подготовка','Есть блокировки'];
const mapParts = fn => Object.fromEntries(parts.map(([key])=>[key,fn(key)]));
const valid = (value,max) => value!=='' && Number.isInteger(+value) && +value>=0 && +value<=max;
const sequence = n => Array.from({length:n},(_,i)=>i);

function Board({row,info,focus}){
  const color=key=>row[key]<info.required[key]?'#f2bc81':'var(--ice)';
  return <figure className="pc-board">
    <svg viewBox="0 0 360 252" aria-hidden="true" fill="none" strokeWidth="1.4" strokeLinejoin="round">
      <g stroke="#55585e">
        <rect x="34" y="12" width="292" height="228" rx="9" fill="var(--panel)"/>
        {[[45,23],[315,23],[45,229],[315,229]].map(([x,y])=><circle key={x+'-'+y} cx={x} cy={y} r="3"/>)}
        {sequence(5).map(i=><path key={i} d={`M${132+i*7} 136v${16-i*2}l14 14v18 M177 ${69+i*7}h${32-i*2}l16 16h22`}/>)}
        {sequence(4).map(i=><rect key={i} x="28" y={44+i*38} width="22" height="26" rx="2" fill="var(--panel-2)"/>)}
        {sequence(9).map(i=><rect key={i} x={78+i*14} y="24" width="9" height="10" rx="1"/>)}
        <path d="M67 49v109h41l14 14v44M307 42v117h-42l-13 13v44M66 204h42M66 211h42"/>
        {sequence(4).map(i=><circle key={i} cx={74+i*10} cy="188" r="4"/>)}
      </g>
      <g stroke={color('cores')} strokeWidth={focus==='cores'?3:1.5}>
        <rect x="87" y="49" width="100" height="90" rx="5" fill="var(--sidebar)"/>
        <rect x="97" y="59" width="80" height="70" rx="4"/>
        {sequence(9).map(i=><path key={i} d={`M${105+i*8} 43v6m0 90v6 M81 ${62+i*8}h6m100 0h6`}/>)}
      </g>
      <g stroke={color('ram')} strokeWidth={focus==='ram'?3:1.5}>
        {[238,269].map(x=><g key={x}><rect x={x} y="36" width="20" height="111" rx="3" fill="var(--sidebar)"/>
          {sequence(5).map(i=><rect key={i} x={x+5} y={43+i*20} width="10" height="15" rx="1" fill={color('ram')} fillOpacity=".24" strokeWidth="1"/>)}</g>)}
      </g>
      <g stroke={color('disk')} strokeWidth={focus==='disk'?3:1.5}>
        <rect x="135" y="178" width="158" height="37" rx="4" fill="var(--sidebar)"/>
        <circle cx="145" cy="196" r="3"/>
        {sequence(7).map(i=><path key={i} d={`M279 ${184+i*4}h13`}/>)}
      </g>
      <g fontSize="15" fontWeight="600" textAnchor="middle">
        <text x="137" y="99" fill={color('cores')}>CPU</text>
        <text x="263" y="166" fill={color('ram')}>ОЗУ</text>
        <text x="213" y="202" fill={color('disk')}>Диск</text>
      </g>
    </svg>
    <figcaption>{parts.some(([k])=>row[k]<info.required[k])&&'Ниже минимума — '}{parts.filter(([key])=>row[key]<info.required[key]).map(([,label])=>label.split(',')[0]).join(', ')||'Оборудование соответствует требованиям'}</figcaption>
  </figure>;
}

async function post(path,body,signal){
  const response=await apiFetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal});
  const data=await response.json();
  if(!response.ok) throw Error(data.error?.message||'Не удалось рассчитать вариант. Проверьте значения.');
  return data;
}

export default function Builder({rows,audit,initial,onSaved,onCompare,onAsk}){
  const [station,select]=useState(initial?.station??rows.find(r=>r.blockers.some(b=>/^(ОЗУ|CPU|Диск):/.test(b.text)))?.id??rows[0].id);
  const [department,setDepartment]=useState('');
  const [scope,setScope]=useState(initial?.scope??'single');
  const [prices,setPrices]=useState(initial?.prices??rates);
  const [budget,setBudget]=useState(initial?.budget??150000);
  const [targets,setTargets]=useState(initial?.targets??null);
  const [focus,setFocus]=useState(null);
  const [result,setResult]=useState(null);
  const [retry,refresh]=useState(0);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const [saved,mark]=useState(false);
  const machines=useMemo(()=>new Map(rows.map(r=>[r.id,r])),[rows]);
  const row=machines.get(station);
  const path='/api/v1/audit/history/'+audit.id+'/scenario';
  const auto=scope==='budget';
  const options=useMemo(()=>{
    if(!Object.values(prices).every(v=>valid(v,1e9)) || (auto&&!valid(budget,1e12))
      || (!auto&&targets&&!parts.every(([key])=>valid(targets[key],1048576)&&+targets[key]>=row[key])))return null;
    return {upgrade:{station,scope,prices:mapParts(k=>+prices[k]),
      budget:auto?+budget:null,targets:auto||!targets?null:mapParts(k=>+targets[k])}};
  },[station,scope,prices,auto,budget,targets,row]);
  useEffect(()=>{
    const ctrl=new AbortController();
    setError('');mark(false);
    if(!options)return;
    const timer=setTimeout(async()=>{
      try{
        const data=await post(path,options,ctrl.signal);
        if(!ctrl.signal.aborted)setResult({options,data});
      }catch(e){if(!ctrl.signal.aborted)setError(e.message);}
    },240);
    return ()=>{ctrl.abort();clearTimeout(timer);};
  },[path,options,retry]);
  const preview=result?.options===options?result?.data:null;
  const info=preview?.upgrade;
  const base=result?.options.upgrade.station===station?result.data.upgrade:null;
  function pick(id){select(id);setTargets(null);setScope('single');setResult(null);}
  async function submit(commit){
    if(!preview||busy)return;
    setBusy(true);setError('');
    try{
      if(commit){
        const data=await post(path,{...options,confirm:preview.fingerprint});
        await onSaved(data.saved_id);
      }else{
        await post(path+'s',{options});mark(true);
      }
    }catch(e){setError(e.message);if(commit)setResult(null);}
    finally{setBusy(false);}
  }
  const values=targets??(base&&mapParts(key=>Math.max(row[key],base.required[key])));
  const change=(key,value)=>setTargets({...values,[key]:value});
  return <section className="upgrade">
    <fieldset disabled={busy}>
      <div className={auto?'up-budget-title':'up-tools'}>
        {auto?<h2>Подбор по бюджету</h2>:<>
        <label>Подразделение<select value={department} disabled={auto} onChange={e=>{
          const d=e.target.value;setDepartment(d);pick(rows.find(r=>!d||r.department===d).id);
        }}><option value="">Все отделы</option>{[...new Set(rows.map(r=>r.department))].sort().map(d=><option key={d}>{d}</option>)}</select></label>
        <label>Рабочее место<select value={station} disabled={auto} onChange={e=>pick(e.target.value)}>
          {rows.filter(r=>!department||r.department===department).map(r=><option key={r.id} value={r.id}>{r.id} · {r.department}</option>)}
        </select></label>
        </>}
        <button type="button" className="ghost-btn" aria-pressed={auto} onClick={()=>setScope(auto?'single':'budget')}>
          {auto?'Вернуться к ПК':'Подобрать по бюджету'}</button>
      </div>
      {auto?<div className="up-budget">
        <label>Общий бюджет, ₽<input type="number" min="0" value={budget} onChange={e=>setBudget(e.target.value)}/></label>
        <p>По всему реестру · {rows.length} ПК. Сначала выбираем самые доступные улучшения, которые переводят ПК в первую волну. Для каждого отдела действуют свои минимумы.</p>
      </div>:<>
        <div className="up-head"><h2>{station}</h2><span>{row.department} · {base?.os||row.targetOs}</span></div>
        {base&&<div className="up-main">
          <Board row={row} info={base} focus={focus}/>
          <div className="up-matrix">
            <div className="up-line"><span>Компонент</span><span>Сейчас</span><span>Минимум</span><span>После</span></div>
            {parts.map(([key,label])=><label className="up-line" key={key}>
              <span>{label}</span><b className={row[key]<base.required[key]?'shortfall':''}>{row[key]}</b>
              <span>{base.required[key]}</span>
              <input aria-label={label+' после'} type="number" min={row[key]} max="1048576" value={values[key]}
                onFocus={()=>setFocus(key)} onBlur={()=>setFocus(null)} onChange={e=>change(key,e.target.value)}/>
            </label>)}
            <button type="button" className="text-button" onClick={()=>setTargets(null)}>По минимуму отдела</button>
            {base.similar>1&&<label className="up-similar"><input type="checkbox" checked={scope==='similar'}
              onChange={e=>setScope(e.target.checked?'similar':'single')}/>Применить ко всем ПК отдела с теми же дефицитами ({base.similar})</label>}
          </div>
        </div>}
      </>}
      <details className="up-prices" open={auto}>
        <summary>Стоимость работ и комплектующих · {JSON.stringify(mapParts(k=>+prices[k]))===JSON.stringify(rates)?'учебные цены':'свои цены'}</summary>
        <p>Цена за обновление одного компонента на одном ПК, в целых рублях. Проверьте физическую совместимость перед закупкой.</p>
        <div className="up-tools">{parts.map(([key,label])=><label key={key}>{label.split(',')[0]}, ₽
          <input type="number" min="0" value={prices[key]} onChange={e=>setPrices({...prices,[key]:e.target.value})}/></label>)}</div>
      </details>
      {(!options)&&<p role="alert">Укажите целые неотрицательные значения. Модернизация не уменьшает характеристики ПК.</p>}
      {error&&<p role="alert">{error} <button type="button" onClick={()=>refresh(n=>n+1)}>Повторить расчёт</button></p>}
      {options&&!info&&!error&&<p role="status">Проверяем оборудование и программы…</p>}
      {info&&<div className="up-result" aria-live="polite">
        <div className="up-head">
          <h3>{auto?'Подбор по реестру · '+preview.changes.length+' из '+info.eligible+' подходящих ПК':
            <>{station} · <span className="up-wave">{info.before===info.after?'Волна '+info.before:'Волна '+info.before+' → '+info.after}</span> · {wave[info.after]}</>}</h3>
          <strong>{rub(info.cost)}</strong>
        </div>
        {!auto&&info.reasons.length>0&&<details open><summary>{preview.changes.length?'Ограничения после замены':'Что мешает переходу'} · {station}</summary>
          <ul>{info.reasons.map((reason,i)=><li key={i}>{reason}</li>)}</ul></details>}
        {auto&&<div className="up-meter"><progress aria-label="Расходы в пределах бюджета" max={+budget||1} value={info.cost}/>
          <span>Из {rub(+budget)}</span></div>}
        <p>Первая волна по реестру <b>{preview.before[0]} → {preview.after[0]}</b> · {auto?'Остаток '+rub(+budget-info.cost):'ПК с изменениями: '+preview.changes.length}</p>
        {preview.changes.length>0?<details><summary>Список изменений</summary>
          {preview.changes.map(item=><p key={item.id}><b>{item.id}</b> · {rub(item.cost)} · Волна {item.before} → {item.after}<br/>
            {parts.filter(([k])=>machines.get(item.id)[k]!==item.hardware[k]).map(([k,label])=>label+' '+machines.get(item.id)[k]+' → '+item.hardware[k]).join(' · ')}
            {item.reasons.length>0&&<><br/>{item.reasons.join(' · ')}</>}</p>)}
        </details>:<p>{auto?'При этих ценах и ограничениях нет подходящих ПК в бюджете.':'Характеристики останутся прежними.'}</p>}
        <div className="up-actions">
          {preview.changes.length>0&&<button className="primary-btn" onClick={()=>saved?onCompare():submit(false)}>{saved?'Открыть сравнение':'Сохранить в сценарии'}</button>}
          <button className="ghost-btn" onClick={()=>onAsk('Объясни прогноз модернизации '+(auto?'по всему реестру':station)+' по проверке №'+audit.id+'. Изменится ПК: '+preview.changes.length+', расходы '+rub(info.cost)+', первая волна '+preview.before[0]+' → '+preview.after[0]+'. '+(auto?'Бюджет '+rub(+budget)+'. В расчёте только ПК, которые перейдут в первую волну':'После замены: ОЗУ '+info.proposed.ram+' ГБ, ядер '+info.proposed.cores+', диск '+info.proposed.disk+' ГБ.')+' Что ещё проверить? Не меняй реестр.')}>Обсудить с ассистентом</button>
        </div>
        {preview.changes.length>0&&<details><summary>Оборудование уже обновлено</summary>
          <p>В новой проверке обновим характеристики выбранных ПК ({preview.changes.length}). Остальные строки и исходный снимок сохранятся.</p>
          <button className="ghost-btn" onClick={()=>submit(true)}>Подтвердить и пересчитать</button>
        </details>}
      </div>}
    </fieldset>
  </section>;
}
