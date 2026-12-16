import {useState, useRef, useEffect} from 'react';
import Icon from '../Icon';
import {request} from './client';

function inline(value) {
  return value.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part,i)=>part.startsWith('**')?
    <strong key={i}>{part.slice(2,-2)}</strong>:part.startsWith('`')?<code key={i}>{part.slice(1,-1)}</code>:part);
}
function cells(line){return line.trim().replace(/^\||\|$/g,'').split('|').map(x=>x.trim());}

export function AnswerText({message}) {
  return message.split(/\n{2,}/).map((part,i)=>{
    const lines=part.split('\n');
    if(lines.length>=2 && lines[0].includes('|') && cells(lines[1]).every(c=>/^:?-{3,}:?$/.test(c))){
      return <div className="table-scroll" key={i}><table><thead><tr>{cells(lines[0]).map((v,n)=><th key={n}>{inline(v)}</th>)}</tr></thead>
        <tbody>{lines.slice(2).map((row,n)=><tr key={n}>{cells(row).map((v,j)=><td key={j}>{inline(v)}</td>)}</tr>)}</tbody></table></div>;
    }
    if(lines.every(l=>/^[-*] /.test(l)))return <ul key={i}>{lines.map((l,n)=><li key={n}>{inline(l.slice(2))}</li>)}</ul>;
    if(/^#{1,4} /.test(part))return <h3 key={i}>{inline(part.replace(/^#+ /,''))}</h3>;
    return <p key={i} style={{'--answer-delay':Math.min(i,4)*55+'ms'}}>{inline(part)}</p>;
  });
}

export function CopyAnswer({text}) {
  const [label,setLabel]=useState('Копировать');
  return <button className="text-button" onClick={async()=>{
    try{await navigator.clipboard.writeText(text);setLabel('Скопировано');}
    catch{setLabel('Выделите текст вручную');}
  }}>{label}</button>;
}

export function Chats({owner,active,chats,open,renamed,close}) {
  const modal=useRef(null);
  const key='pinned-chats:'+owner;
  const [pins,setPins]=useState(()=>{try{return JSON.parse(localStorage.getItem(key))||[];}catch{return [];}});
  const [q,setQ]=useState('');
  const [error,setError]=useState('');
  const [edit,setEdit]=useState(null);
  useEffect(()=>{const el=modal.current;el.showModal();return ()=>el.close();},[]);
  async function save(e){
    e.preventDefault();
    try {
      const row=await request('/conversations/'+edit.id,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({title:edit.title.trim()})});
      renamed(row);setEdit(null);
    }catch(err){setError(err.message);}
  }
  const list=chats.filter(c=>c.title.toLowerCase().includes(q.trim().toLowerCase())).sort((a,b)=>Number(pins.includes(b.id))-Number(pins.includes(a.id)));
  return <dialog className="file-dialog" ref={modal} onCancel={close} aria-label="История диалогов">
    <div className="file-dialog-body"><header><h2>Диалоги</h2><button className="icon-button" aria-label="Закрыть" onClick={close}><Icon name="close"/></button></header>
    <input type="search" aria-label="Поиск диалога" placeholder="Найти по названию" value={q} onChange={e=>setQ(e.target.value)}/>
    {error&&<p role="alert">{error}</p>}
    {!list.length&&<p>Диалогов с таким названием пока нет.</p>}
    {list.map(c=><section key={c.id}>{edit?.id===c.id?<form onSubmit={save}>
      <input type="search" aria-label="Название" required maxLength={120} value={edit.title} onChange={e=>setEdit({...edit,title:e.target.value})}/>
      <button className="text-button" disabled={!edit.title.trim()}>Сохранить</button>
    </form>:<>
      <button className="chat-title" aria-current={active===c.id} onClick={()=>{close();open(c.id);}}>{c.title}</button>
      <small>{c.audit_session_id?'Проверка №'+c.audit_session_id:'Без реестра'}</small>
      <div className="planning-tools"><button className="text-button" onClick={()=>setEdit(c)}>Переименовать</button>
      <button className="text-button" onClick={()=>{
        const next=pins.includes(c.id)?pins.filter(id=>id!==c.id):[c.id,...pins];
        setPins(next);try{localStorage.setItem(key,JSON.stringify(next));}catch{setError('Закрепление доступно только до закрытия окна.');}
      }}>{pins.includes(c.id)?'Открепить':'Закрепить'}</button></div></>}</section>)}
    </div></dialog>;
}

export function DocumentView({chatId,item}) {
  const [data,setData]=useState(null);
  const [error,setError]=useState('');
  const modal=useRef(null);
  async function read(){
    try {
      const file=await request('/conversations/'+chatId+'/materials/'+item.id);
      if(file.digest!==item.digest)throw Error('Версия документа изменилась.');
      setData(file);setError('');
    }catch(e){setError(e.message);}
  }
  useEffect(()=>{if(data){modal.current.showModal();modal.current.querySelector('mark')?.scrollIntoView({block:'center'});}},[data]);
  return <><button className="text-button" onClick={read}>Открыть документ</button>
    {error&&<p role="alert">{error}</p>}
    {data&&<dialog ref={modal} onCancel={()=>setData(null)} className="file-dialog document-view" aria-label={data.name}>
      <div className="file-dialog-body"><header><h3>{data.name}</h3><button className="icon-button" onClick={()=>setData(null)} aria-label="Закрыть"><Icon name="close"/></button></header>
      <pre>{data.text.split(/\r?\n/).map((line,i)=>i+1>=item.line&&i<item.line-1+item.excerpt.split('\n').length?
        <mark key={i}>{line+'\n'}</mark>:line+'\n')}</pre></div>
    </dialog>}</>;
}
