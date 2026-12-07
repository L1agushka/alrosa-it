import { useEffect, useState } from 'react';
import { request } from './client';

const labels = { department:'Подразделение', user_fullname:'Сотрудник', current_os:'Текущая ОС', ram_gb:'ОЗУ, ГБ', cpu_cores:'Ядра CPU', disk_gb:'Диск, ГБ', installed_software:'Программы' };
const value = input => Array.isArray(input) ? input.join(', ') : input === null || input === '' ? 'Не указано' : String(input);

export default function ChangeProposal({ chatId, turn, canEdit, onApplied }) {
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let live = true;
    request(`/conversations/${chatId}/changes/${turn.id}`).then(data => { if(live) setPreview(data); }).catch(failure => { if(live) setError(failure.message); });
    return () => { live = false; };
  }, [chatId, turn.id]);
  const apply = async () => {
    setBusy(true); setError('');
    try {
      const result = await request(`/conversations/${chatId}/changes/${turn.id}`, { method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_base_audit_id:preview.base_audit_id}) });
      setPreview(old => ({...old,applied_audit_id:result.audit_id}));
      await onApplied(result.audit_id);
    } catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  };
  return <section className="change-proposal" aria-label="Предложенные изменения реестра">
    <h3>{preview?.applied_audit_id ? 'Изменения применены' : 'Проверьте изменения реестра'}</h3>
    {error && <p role="alert" className="inline-error">{error}</p>}
    {!preview && !error && <p role="status">Проверяем строки и значения…</p>}
    {preview?.applied_audit_id ? <p>Создан аудит №{preview.applied_audit_id}. Исходный снимок сохранён.</p> : preview && <>
      <p>Изменятся <strong>{preview.affected_rows}</strong> из {preview.total_rows} строк аудита №{preview.base_audit_id}. После подтверждения создадим новый снимок и пересчитаем готовность.</p>
      <p className="proposal-scope">{turn.response.changes.map(change => [change.selector.department && `Подразделение: ${change.selector.department}`, change.selector.workstation_ids?.length && `Номера: ${change.selector.workstation_ids.join(', ')}`, change.selector.user_fullname && `Сотрудник: ${change.selector.user_fullname}`].filter(Boolean).join(' · ')).join('; ')}</p>
      <div className="change-sample">{preview.sample.slice(0,3).map(row => <div key={row.workstation_id}><strong>{row.workstation_id}</strong>{row.fields.map(field => <p key={field.field}><span>{labels[field.field] || field.field}</span><del>{value(field.before)}</del><span aria-hidden="true"> → </span><ins>{value(field.after)}</ins></p>)}</div>)}</div>
      {preview.sample.length > 3 && <details className="more-changes"><summary>Посмотреть ещё {preview.sample.length - 3} изменяемых строк</summary><div className="change-sample">{preview.sample.slice(3).map(row => <div key={row.workstation_id}><strong>{row.workstation_id}</strong>{row.fields.map(field => <p key={field.field}><span>{labels[field.field] || field.field}</span><del>{value(field.before)}</del><span aria-hidden="true"> → </span><ins>{value(field.after)}</ins></p>)}</div>)}</div></details>}
      {preview.affected_rows > preview.sample_limit && <p className="muted">В предпросмотре первые {preview.sample_limit} строк. Операция затронет все {preview.affected_rows} строк, выбранных условием.</p>}
      <button className="primary-btn" disabled={busy || !canEdit || !preview.affected_rows} onClick={apply}>{busy ? 'Применяем изменения…' : 'Применить и пересчитать'}</button>
      {!canEdit && <p className="muted">Применить правки может аналитик или администратор.</p>}
    </>}
  </section>;
}
