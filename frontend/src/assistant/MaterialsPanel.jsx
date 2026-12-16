import { useEffect, useState } from 'react';
import { documentTypes } from './documents.mjs';
import { DocumentView } from './ChatExtras';
import { request } from './client';

export default function MaterialsPanel({ chatId, onSearch, onUploaded, busy, compact = false }) {
  const [materials,setMaterials]=useState(null);
  const [query,setQuery]=useState('');
  const [failure,setFailure]=useState('');
  const [uploading,setUploading]=useState(false);
  const [retry,setRetry]=useState(0);
  const path=`/conversations/${chatId}/materials`;
  useEffect(()=>{
    const controller=new AbortController();
    request(path,{signal:controller.signal}).then(data=>{if(!controller.signal.aborted){setMaterials(data);setFailure('');}})
      .catch(error=>{if(!controller.signal.aborted)setFailure(error.message);});
    return ()=>controller.abort();
  },[path,retry]);
  const upload=async event=>{
    const files=Array.from(event.target.files);
    event.target.value='';
    if(!files.length)return;
    setUploading(true);
    setFailure('');
    const failures=[];
    let saved=false;
    for(const file of files){
      const data=new FormData();
      data.set('file',file);
      try {
        const row=await request(path,{method:'POST',body:data});
        setMaterials(old=>old?.some(entry=>entry.id===row.id)?old:[row,...(old||[])]);
        saved=true;
      } catch(error) {
        failures.push(`${file.name} — ${error.message}`);
      }
    }
    setFailure(failures.join(' · '));
    setUploading(false);
    if(saved)onUploaded?.();
  };
  return <section className="conditions-panel materials-panel">
    {!compact&&<h2>Материалы проекта</h2>}<p className="muted">PDF с текстом, DOCX, TXT и MD до 900 КБ. До 128 КБ текста на документ. Поиск выполняется на сервере проекта. В режиме внешней модели релевантные фрагменты могут войти в запрос.</p>
    <label className="upload-action">{uploading?'Сохраняем…':'Добавить материалы'}<input aria-label="Добавить документы" type="file" accept={documentTypes} multiple disabled={busy||uploading} onChange={upload}/></label>
    {failure&&<p role="alert">{failure} {!materials&&<button className="text-button" onClick={()=>setRetry(n=>n+1)}>Повторить</button>}</p>}
    {!materials&&!failure&&<p role="status">Загружаем список материалов…</p>}
    {materials?.length===0&&<p>В проекте пока нет материалов.</p>}
    {materials?.length>0&&<><ul className="materials-list">{materials.map(item=><li key={item.id}><strong>{item.name}</strong><small>{item.created_at?new Date(item.created_at+'Z').toLocaleString('ru-RU'):'Общий документ'} · {item.digest.slice(0,8)}</small>
      <DocumentView chatId={chatId} item={{...item,line:0,excerpt:''}}/></li>)}</ul>
      <form className="conditions-form" onSubmit={event=>{event.preventDefault();if(query.trim())onSearch(query.trim());}}>
        <label>Вопрос по материалам <input aria-label="Вопрос по материалам" value={query} maxLength={400} onChange={event=>setQuery(event.target.value)} placeholder="Например, порядок проверки печати"/></label>
        <button className="primary-btn" disabled={busy||!query.trim()}>Найти фрагменты</button>
      </form></>}
  </section>;
}
