import { useEffect, useState } from 'react';
import { request } from './client';

const labels = { department:'Подразделение', user_fullname:'Сотрудник', current_os:'Текущая ОС', ram_gb:'ОЗУ, ГБ', cpu_cores:'Ядра CPU', disk_gb:'Диск, ГБ', installed_software:'Программы' };
const value = input => Array.isArray(input) ? input.join(', ') : input === null || input === '' ? 'Не указано' : String(input);

export default function ChangeProposal({ chatId, turn, canEdit, onApplied }) {
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [employeeNames, setEmployeeNames] = useState({});
  const [reload, setReload] = useState(0);
  useEffect(() => {
    setPreview(null);
    setError('');
    let live = true;
    request(`/conversations/${chatId}/changes/${turn.id}`).then(data => { if(live) setPreview(data); }).catch(failure => { if(live) setError(failure.message); });
    return () => { live = false; };
  }, [chatId, turn.id, reload]);
  const apply = async () => {
    setBusy(true); setError('');
    try {
      const result = await request(`/conversations/${chatId}/changes/${turn.id}`, { method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_base_audit_id:preview.base_audit_id, expected_impact:preview.impact?.token, employee_names:employeeNames, policy_revision:preview.blocker?.policy_revision}) });
      setPreview(old => ({...old,applied_audit_id:result.audit_id}));
      await onApplied(result.audit_id);
    } catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  };
  return <section className="change-proposal" aria-label={turn.response.blocker_proposal ? 'Предложенный блокер' : 'Предложенные изменения реестра'}>
    <h3>{preview?.applied_audit_id ? 'Изменения применены' : turn.response.blocker_proposal ? 'Проверьте новое правило блокировки' : 'Проверьте изменения реестра'}</h3>
    {error && <p role="alert" className="inline-error">{error}</p>}
    {error && !preview?.applied_audit_id && <button type="button" onClick={()=>setReload(n=>n+1)}>Обновить предпросмотр</button>}
    {!preview && !error && <p role="status">Проверяем строки и значения…</p>}
    {preview?.applied_audit_id ? <p>Создан аудит №{preview.applied_audit_id}. Исходный снимок сохранён.</p> : preview && <>
      <p>{(preview.updated_rows ?? preview.affected_rows) > 0 && <>Строк к обновлению в аудите №{preview.base_audit_id} — <strong>{preview.updated_rows ?? preview.affected_rows}</strong> из {preview.total_rows}. </>}
        {preview.additions?.length > 0 && <>Новых рабочих мест — <strong>{preview.additions.length}</strong>. </>}
        После подтверждения создадим новый снимок и пересчитаем готовность.</p>
      {turn.response.changes?.length > 0 && <p className="proposal-scope">{turn.response.changes.map(change => [change.selector.department && `Подразделение: ${change.selector.department}`, change.selector.workstation_ids?.length && `Номера: ${change.selector.workstation_ids.join(', ')}`, change.selector.user_fullname && `Сотрудник: ${change.selector.user_fullname}`].filter(Boolean).join(' · ')).join('; ')}</p>}
      {preview.additions?.length > 0 && <div className="change-sample">
        {preview.additions.map(row => <div key={row.workstation_id}>
          <strong>{row.workstation_id}</strong>
          {Object.entries(labels).filter(([field]) => field !== 'user_fullname').map(([field, label]) =>
            <p key={field}><span>{label}</span>{value(row[field]) || 'Нет'}</p>)}
          {canEdit && <label className="login-field">Имя сотрудника (необязательно)
            <input className="search" value={employeeNames[row.workstation_id] ?? ''} maxLength={255} disabled={busy}
              onChange={event=>setEmployeeNames(old=>({...old,[row.workstation_id]:event.target.value}))}/>
          </label>}
        </div>)}
        {canEdit && <small>Имя из этой формы сохраняется в реестре и не отправляется модели.</small>}
      </div>}
      {preview.blocker && <div className="change-sample"><div>
        <strong>{preview.blocker.software_name}</strong>
        <p><span>Подразделение</span>{preview.blocker.department}</p>
        <p><span>Совпадение по части названия</span>{preview.blocker.pattern}</p>
        <p><span>Причина</span>{preview.blocker.reason}</p>
        <p><span>Рабочих мест с совпадением в этой проверке</span>{preview.blocker.matching_workstations}</p>
      </div></div>}
      {preview.sample?.length > 0 && <div className="change-sample">{preview.sample.slice(0,3).map(row => <div key={row.workstation_id}><strong>{row.workstation_id}</strong>{row.fields.map(field => <p key={field.field}><span>{labels[field.field] || field.field}</span><del>{value(field.before)}</del><span aria-hidden="true"> → </span><ins>{value(field.after)}</ins></p>)}</div>)}</div>}
      {preview.sample?.length > 3 && <details className="more-changes"><summary>Посмотреть ещё {preview.sample.length - 3} изменяемых строк</summary><div className="change-sample">{preview.sample.slice(3).map(row => <div key={row.workstation_id}><strong>{row.workstation_id}</strong>{row.fields.map(field => <p key={field.field}><span>{labels[field.field] || field.field}</span><del>{value(field.before)}</del><span aria-hidden="true"> → </span><ins>{value(field.after)}</ins></p>)}</div>)}</div></details>}
      {(preview.updated_rows ?? preview.affected_rows) > preview.sample_limit && <p className="muted">В предпросмотре первые {preview.sample_limit} обновляемых строк.</p>}
      {preview.impact && <>
        <p>Весь реестр до и после пересчёта по действующим правилам</p>
        <div className="impact-waves">{preview.impact.before.map((count,i)=>
          <span key={i}>Волна {i+1}<strong>{count} → {preview.impact.after[i]}</strong></span>
        )}</div>
      </>}
      <button className="primary-btn" disabled={busy || !!error || !canEdit || (!preview.affected_rows && !preview.blocker)} onClick={apply}>{busy ? 'Применяем изменения…' : preview.blocker ? 'Добавить блокер и пересчитать' : 'Применить и пересчитать'}</button>
      {!canEdit && <p className="muted">Применить правки может аналитик или администратор.</p>}
    </>}
  </section>;
}
