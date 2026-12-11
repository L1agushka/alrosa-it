import { useMemo, useState } from 'react';
import { apiFetch } from '../api';

export default function InventoryPanel({ rows, auditId, onPrompt, onMove, canEdit, canMove }) {
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(0);
  const [scope, setScope] = useState('department');
  const [source, setSource] = useState('');
  const [destination, setDestination] = useState('');
  const [groupName, setGroupName] = useState('');
  const [notice, setNotice] = useState('');
  const [creating,setCreating]=useState(false);
  const departments=[...new Set(rows.map(row=>row.department))].sort();
  const createGroup=async event=>{
    event.preventDefault();if(!groupName.trim()||creating)return;
    setCreating(true);setNotice('');
    try {
      const response=await apiFetch('/api/v1/criteria/groups',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:groupName.trim()})});
      if(!response.ok)throw new Error('Не удалось создать отдел. Проверьте название и права.');
      setNotice(`Отдел «${groupName.trim()}» доступен в критериях групп.`);setDestination(groupName.trim());setGroupName('');
    }catch(error){setNotice(error.message);}finally{setCreating(false);}
  };
  const filtered = useMemo(() => rows.filter(row => `${row.workstation_id} ${row.user_fullname || ''} ${row.department}`.toLocaleLowerCase('ru').includes(query.toLocaleLowerCase('ru'))), [rows, query]);
  const visible = filtered.slice(page * 25, (page + 1) * 25);
  return <section className="inventory-panel" aria-label="Таблица сотрудников и рабочих мест">
    <h2>Реестр рабочих мест</h2><p className="muted">{auditId ? `Аудит №${auditId} · ` : ''}{rows.length} строк. Правки из промпта сначала показываются для проверки.</p>
    {canEdit&&<details className="department-tools"><summary>Управление отделами</summary>
      <form onSubmit={createGroup}><label>Новый отдел <input aria-label="Новый отдел" value={groupName} maxLength={120} onChange={e=>setGroupName(e.target.value)}/></label><button className="ghost-btn" disabled={creating||!groupName.trim()}>Создать отдел</button></form>
      {notice&&<p role="status">{notice}</p>}
      {canMove&&<form onSubmit={event=>{event.preventDefault();if(source&&destination.trim())void onMove({[scope]:source,destination:destination.trim()});}}>
        <label>Что изменить <select aria-label="Что изменить" value={scope} onChange={e=>{setScope(e.target.value);setSource('');}}><option value="department">Весь отдел</option><option value="workstation_id">Одно рабочее место</option></select></label>
        <label>{scope==='department'?'Исходный отдел':'Номер места'} {scope==='department'?<select aria-label="Исходный отдел" required value={source} onChange={e=>setSource(e.target.value)}><option value="">Выберите отдел</option>{departments.map(name=><option key={name}>{name}</option>)}</select>:<input aria-label="Номер места" required value={source} onChange={e=>setSource(e.target.value.trim())}/>}</label>
        <label>Новое подразделение <input aria-label="Новое подразделение" required value={destination} maxLength={120} onChange={e=>setDestination(e.target.value)}/></label>
        <button className="primary-btn" disabled={!source||!destination.trim()||source===destination.trim()}>Показать изменения</button>
      </form>}
    </details>}
    <label className="sr-only" htmlFor="inventory-search">Найти сотрудника или рабочее место</label><input id="inventory-search" className="search" placeholder="Сотрудник, номер или подразделение…" value={query} onChange={e => { setQuery(e.target.value); setPage(0); }}/>
    <div className="inventory-table"><table><thead><tr><th>Рабочее место / сотрудник</th><th>Подразделение</th><th>ОЗУ</th></tr></thead><tbody>{visible.map(row => <tr key={row.workstation_id}><td><strong>{row.workstation_id}</strong><span>{row.user_fullname || 'Не указан'}</span><details><summary>Конфигурация</summary><p>{row.cpu_cores} ядер · {row.disk_gb} ГБ · {row.current_os || 'ОС не указана'}</p><p>{row.installed_software.join(', ') || 'Нет сведений о ПО'}</p></details></td><td>{row.department}</td><td>{row.ram_gb} ГБ</td></tr>)}</tbody></table>{!visible.length && <p className="empty">Совпадений нет. Попробуйте другой запрос.</p>}</div>
    <div className="inventory-pagination"><button disabled={!page} onClick={() => setPage(value => value - 1)}>Назад</button><span>{filtered.length ? `${page * 25 + 1}–${Math.min((page + 1) * 25, filtered.length)} из ${filtered.length}` : '0 строк'}</span><button disabled={(page + 1) * 25 >= filtered.length} onClick={() => setPage(value => value + 1)}>Далее</button></div>
    <button className="text-button" onClick={() => onPrompt('Установи ОЗУ 16 ГБ для подразделения "НАЗВАНИЕ"')}>Изменить данные через ассистента</button>
    <p className="context-note">Таблица содержит сотрудников и их АРМ. Учётные записи для входа в сервис здесь не редактируются.</p>
  </section>;
}
