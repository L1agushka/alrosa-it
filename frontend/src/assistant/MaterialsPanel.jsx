import { useEffect, useState } from 'react';
import { request } from './client';

export default function MaterialsPanel({ chatId, onSearch, busy }) {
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
    const file=event.target.files[0];event.target.value='';if(!file)return;
    const data=new FormData();data.set('file',file);setUploading(true);setFailure('');
    try { const row=await request(path,{method:'POST',body:data});setMaterials(old=>old?.some(entry=>entry.id===row.id)?old:[row,...(old||[])]); }
    catch(error){setFailure(error.message);} finally{setUploading(false);}
  };
  return <section className="conditions-panel materials-panel">
    <h2>Материалы проекта</h2><p className="muted">Добавьте внутренние инструкции в TXT или Markdown. Поиск в материалах выполняется на сервере проекта.</p>
    <label className="upload-action">{uploading?'Сохраняем…':'Добавить материал'}<input aria-label="Добавить материал TXT или Markdown" type="file" accept=".txt,.md" disabled={uploading} onChange={upload}/></label>
    {failure&&<p role="alert">{failure} {!materials&&<button className="text-button" onClick={()=>setRetry(n=>n+1)}>Повторить</button>}</p>}
    {!materials&&!failure&&<p role="status">Загружаем список материалов…</p>}
    {materials?.length===0&&<p>В проекте пока нет материалов.</p>}
    {materials?.length>0&&<><ul className="materials-list">{materials.map(item=><li key={item.id}><strong>{item.name}</strong><small>Версия {item.digest.slice(0,8)}</small></li>)}</ul>
      <form className="conditions-form" onSubmit={event=>{event.preventDefault();if(query.trim())onSearch(query.trim());}}>
        <label>Вопрос по материалам <input aria-label="Вопрос по материалам" value={query} maxLength={400} onChange={event=>setQuery(event.target.value)} placeholder="Например, порядок проверки печати"/></label>
        <button className="primary-btn" disabled={busy||!query.trim()}>Найти фрагменты</button>
      </form></>}
  </section>;
}
