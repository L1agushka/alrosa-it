import { useEffect, useRef, useState } from 'react';
import { apiFetch } from '../api';
import Icon from '../Icon';
import { request } from './client';

import { checkDocuments, documentTypes, materialDate, changedLimits, requirementImpact } from './documents.mjs';

// Adapted from Sinoniks ChatAttachments. Keep local files local until the user sends.
export function AttachmentTray({ files, remove, busy, progress }) {
  if (!files.length) return null;
  return <div className="attachment-tray" aria-label="Файлы к вопросу">
    {files.map(item => <button type="button" key={item.id || item.name} disabled={busy}
      aria-label={`Открепить ${item.name}`} title={`Открепить ${item.name}`} onClick={() => remove(item)}>
      <Icon name="file"/><span>{item.name}</span>{item.digest && <small>{item.digest.slice(0,6)}</small>}<Icon name="close"/>
    </button>)}
    <small role="status">{progress || 'Поиск только в выбранных файлах'}</small>
  </div>;
}

function Comparison({files,chatId,audit}) {
  const [comparison,setComparison]=useState(null);
  async function compare(){
    setComparison({loading:true});
    try{
      const documents=await Promise.all(files.map(item=>request('/conversations/'+chatId+'/materials/'+item.id)));
      if(documents.some((d,i)=>d.digest!==files[i].digest))throw Error('Версия изменилась. Выберите документы ещё раз.');
      const lines=documents.map(d=>d.text.split(/\r?\n/).map(s=>s.trim()));
      const diff=lines.map((list,i)=>{
        const other=new Set(lines[1-i]);
        return list.map((value,index)=>({value,n:index+1})).filter(x=>x.value&&!other.has(x.value));
      });
      let impact=[], unavailable=false;
      if(audit){
        try{
          const response=await apiFetch('/api/v1/audit/history/'+audit);
          if(!response.ok)throw Error();
          impact=requirementImpact(diff,(await response.json()).workstations);
        }catch{unavailable=true;}
      }
      const linked=new Set(impact.map(item=>item.lines[0].n));
      setComparison({diff,impact,unavailable,limits:changedLimits(diff).filter(pair=>!linked.has(pair[0].n))});
    }catch(e){setComparison({error:e.message});}
  }
  return <section>
    <button type="button" className="text-button" disabled={comparison?.loading} onClick={compare}>Сравнить текст без модели</button>
    {comparison?.error&&<p role="alert">{comparison.error}</p>}
    {comparison?.diff&&<>
      {comparison.unavailable&&<p role="alert">Не удалось сопоставить требования с реестром.</p>}
      {comparison.impact.length>0&&<div className="limit-changes">
        <strong>Влияние на проверку №{audit}</strong>
        <p>Сравниваем первый выбранный файл со вторым. Учитываем только явные минимумы по отделам или всему реестру. Правила не меняются.</p>
        {comparison.impact.map(({lines,raised,ids})=><section key={lines[0].n}>
          {lines.map((line,i)=><p key={i}><b>{files[i].name} · {files[i].digest.slice(0,8)} · строка {line.n}</b><br/>{line.value}</p>)}
          <strong>{raised?'Перестанут соответствовать этому требованию':'Начнут соответствовать этому требованию'} · {ids.length} ПК</strong>
          {!!ids.length&&<details><summary>Рабочие места</summary><p>{ids.join(', ')}</p></details>}
        </section>)}
      </div>}
      {comparison.limits.length>0&&<div className="limit-changes">
        <strong>Различаются значения в похожих строках ({comparison.limits.length})</strong>
        {comparison.limits.slice(0,5).map(pair=><div key={pair[0].n}>{pair.map((row,i)=><p key={i}>
          <b>{files[i].name} · {files[i].digest.slice(0,8)} · строка {row.n}</b><br/>{row.value}
        </p>)}</div>)}
        <p>{comparison.limits.length>5?'Здесь показаны первые пять пар. ':''}Сверьте редакции перед изменением правил. Расчёт по реестру остаётся прежним.</p>
      </div>}
      <p>Показаны строки, которые встречаются только в одном файле. Порядок строк и число повторов не учитываются.</p>
      {comparison.diff.map((changes,i)=><details key={files[i].id} open>
        <summary>{files[i].name} · {files[i].digest.slice(0,8)} · {materialDate(files[i].created_at)} · Отличий — {changes.length}</summary>
        {changes.slice(0,50).map(row=><p key={row.n}>{row.n} · {row.value}</p>)}
        {changes.length>50&&<p>Показаны первые 50 отличий.</p>}
      </details>)}
    </>}
  </section>;
}

export function AttachmentDialog({ privateMode, chatId, files, onSelect, onFiles, onClose, audit, children }) {
  const modal = useRef(null);
  const [scope,setScope]=useState('');
  const [search, setSearch] = useState('');
  const [library, setLibrary] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    const dialog = modal.current;
    dialog.showModal();
    const controller = new AbortController();
    request(chatId ? `/conversations/${chatId}/materials` : '/materials', {signal:controller.signal})
      .then(rows => { if (!controller.signal.aborted) setLibrary(rows); })
      .catch(err => { if (!controller.signal.aborted) setError(err.message); });
    return () => { controller.abort(); dialog.close(); };
  }, [chatId]);
  const rows = library?.filter(row => (!scope||(scope==='chat')===Boolean(row.created_at)) && row.name.toLowerCase().includes(search.toLowerCase().trim()));
  return <dialog ref={modal} className="file-dialog" aria-labelledby="file-dialog-title"
    onCancel={onClose} onClick={e => { if(e.target === modal.current) onClose(); }}>
    <div className="file-dialog-body">
      <header><h2 id="file-dialog-title">Файлы чата</h2>
        <button type="button" className="icon-button" aria-label="Закрыть файлы" onClick={onClose}><Icon name="close"/></button>
      </header>
      <label className="file-drop-action"><Icon name="paperclip"/>Прикрепить документы
        <input type="file" multiple accept={documentTypes} aria-label="Прикрепить документы" onChange={e => {
          const next = Array.from(e.target.files);
          e.target.value = '';
          const issue = checkDocuments(next, files);
          if (issue) { setError(issue); return; }
          if (next.length) { onFiles(next); onClose(); }
        }}/>
      </label>
      <p>До 5 файлов PDF, DOCX, TXT или MD по 900 КБ. До 128 КБ текста на файл. Сканы без текста не поддерживаются.</p>
      <section aria-label="Реестр"><h3>{audit ? `Реестр №${audit}` : 'Реестр'}</h3>{children}</section>
      <section aria-label="База знаний">
        <h3>База знаний чата</h3>
        <p>Без выбора используются последние версии. {privateMode?'Поиск выполняется на сервере проекта. Внешняя модель отключена.':'При обращении к модели ей могут передаваться найденные фрагменты.'}</p>
        {error && <p role="alert">{error}</p>}
        {!library && !error && <p role="status">Загружаем список…</p>}
        {!!library?.length && <input type="search" placeholder="Поиск по названию" aria-label="Поиск по названию" value={search} onChange={e => setSearch(e.target.value)}/>}
        {rows?.length === 0 && <p>{library.length ? 'Совпадений нет' : 'Здесь появятся отправленные документы.'}</p>}
        {!!library?.length&&<div className="answer-tools">{[['','Все'],['base','Общие'],['chat','В чате']].map(([value,label])=>
          <button type="button" className="text-button" aria-pressed={scope===value} key={value} onClick={()=>setScope(value)}>{label}</button>)}</div>}
        {chatId&&files.length===2&&files.every(f=>f.id)&&<Comparison audit={audit} key={[audit,...files.map(f=>f.id)].join(':')} files={files} chatId={chatId}/>}
        <div className="file-library">
          {rows?.map(item => {
            const selected = files.some(f => f.id === item.id);
            return <button type="button" key={item.id} aria-pressed={selected} disabled={!selected && files.length >= 5}
              onClick={() => onSelect(selected ? files.filter(f => f.id !== item.id) : [...files, item])}>
              <Icon name={selected ? 'check' : 'file'}/><span>{item.name}</span><small title={item.digest}>{item.created_at&&"v"+(library.filter(x=>x.name===item.name).reverse().findIndex(x=>x.id===item.id)+1)+" · "}{item.created_at ? (library.find(row=>row.name===item.name)?.id===item.id?'Текущая · ':'')+materialDate(item.created_at) : 'Общий'}</small>
            </button>;
          })}
        </div>
      </section>
      <footer><button className="primary-btn" type="button" onClick={onClose}>{files.length ? `Готово · ${files.length} из 5` : 'К сообщению'}</button></footer>
    </div>
  </dialog>;
}
