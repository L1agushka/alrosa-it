import { useEffect, useId, useState } from 'react';
import { request } from './client';
import PlanSteps from './PlanSteps';

const fields = [
  ['target', 'Целевая ОС и офис', 'Версии целевой ОС и офисного пакета'],
  ['software', 'Критичные программы', 'Программы, версии и проверенные замены'],
  ['workflows', 'Рабочие сценарии', 'Документы, макросы и операции, проверенные пользователями'],
  ['peripherals', 'Периферия', 'Модели устройств и результаты проверки'],
  ['integrations', 'Интеграции', 'Системы, обмены и доступы, которые нужно проверить'],
];
const statuses = { unknown: 'Неизвестно', verify: 'Нужно проверить', confirmed: 'Подтверждено' };
const empty = () => ({...Object.fromEntries(fields.map(([key]) => [key, {status:'unknown', detail:''}])),steps:[]});

// Grouped readiness checks adapted from Sinoniks workspace/ProjectReadiness.tsx (b879241).
function Readiness({ conditions, stale, draft }) {
  const id = useId();
  const confirmed = fields.filter(([key]) => conditions[key].status === 'confirmed').length;
  return <section className="migration-readiness" aria-labelledby={id}>
    <h3 id={id}>{draft ? 'Проверка черновика условий' : 'Проверка условий'}</h3>
    <p>{confirmed} из {fields.length} подтверждено пользователем.</p>
    {stale && <p>Эта версия относится к другому реестру. Сверьте условия перед сохранением новой версии.</p>}
    <ul>{fields.filter(([key]) => conditions[key].status !== 'confirmed').map(([key, label]) =>
      <li key={key}><strong>{label}</strong><span>{statuses[conditions[key].status]}</span></li>)}
    </ul>
    <p className="muted">Подтверждение условий само по себе не меняет оценку рабочих мест.</p>
  </section>;
}

function downloadVersion(version) {
  const content = [`План перехода. Версия ${version.revision}`, version.audit_id ? `Проверка №${version.audit_id}` : 'Без реестра',
    ...version.conditions.steps.map((step,index)=>`${index+1}. ${step.title}\n${step.owner}\n${step.criteria}`),
    ...fields.map(([key,label]) => `${label} — ${statuses[version.conditions[key].status]}\n${version.conditions[key].detail || 'Сведения не внесены.'}`),
  ].join('\n\n');
  const url = URL.createObjectURL(new Blob([content], {type:'text/plain;charset=utf-8'}));
  const link = document.createElement('a'); link.href = url; link.download = `migration-conditions-v${version.revision}.txt`; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function ConditionsPanel({ chatId, suggestedSteps }) {
  const [history, setHistory] = useState(null);
  const [version, setVersion] = useState(null);
  const [draft, setDraft] = useState(empty);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [retry, setRetry] = useState(0);
  const [conflict, setConflict] = useState(false);
  const path = `/conversations/${chatId}/conditions`;
  const latest = history?.versions[0];
  const saved = history?.versions.find(item => item.revision === version);
  const historical = Boolean(saved && saved.revision !== latest.revision);
  const stale = Boolean(saved && saved.audit_id !== history.audit_id);
  const dirty = JSON.stringify(draft) !== JSON.stringify(saved?.conditions || empty());

  useEffect(() => {
    const controller = new AbortController();
    request(path, {signal:controller.signal}).then(data => {
      if (controller.signal.aborted) return;
      const head = data.versions[0];
      setHistory(data); setVersion(head?.revision ?? null); setDraft(head?.conditions || empty()); setConflict(false); setError('');
    }).catch(failure => { if (!controller.signal.aborted) setError(failure.message); });
    return () => controller.abort();
  }, [path, retry]);

  const save = async event => {
    event.preventDefault();
    if (!history || historical || saving || conflict) return;
    if (draft.steps.some(step=>!step.title.trim())) {setError('Напишите действие для каждого шага плана.');return;}
    setSaving(true); setError('');
    try {
      const result = await request(path, {method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify({
        expected_revision: latest?.revision ?? 0, expected_audit_id: history.audit_id, conditions: draft,
      })});
      setHistory(old => ({...old, versions:[result, ...old.versions.filter(item => item.revision !== result.revision)].slice(0,25)}));
      setVersion(result.revision); setDraft(result.conditions);
    } catch (failure) { setError(failure.message); setConflict(failure.status === 409); }
    finally { setSaving(false); }
  };

  if (!history) return <div className="diagram-status" role="status">{error || 'Загружаем условия перехода…'}{error && <button className="text-button" onClick={() => setRetry(n => n+1)}>Повторить</button>}</div>;
  return <div className="conditions-panel">
    <h2>План перехода</h2>
    <p className="muted">Соберите шаги миграции и сохраните версию вместе с условиями проверки.</p>
    {latest && <div className="conditions-version">
      <label>Версия плана <select aria-label="Версия плана" value={version || ''} disabled={dirty || saving} onChange={event => {
        const item = history.versions.find(entry => entry.revision === Number(event.target.value));
        if (item) { setVersion(item.revision); setDraft(item.conditions); }
      }}>{history.versions.map(item => <option key={item.revision} value={item.revision}>Версия {item.revision} · {item.audit_id ? `проверка №${item.audit_id}` : 'без реестра'}</option>)}</select></label>
      <button className="ghost-btn" type="button" onClick={() => downloadVersion(saved)}>Скачать версию</button>
    </div>}
    {historical && <p className="muted">Открыта сохранённая версия. Для редактирования выберите последнюю.</p>}
    {stale && <p role="status">Версия относится к другому реестру. Сверьте шаги и условия перед сохранением.</p>}
    <form onSubmit={save} className="conditions-form">
      <PlanSteps steps={draft.steps} update={steps=>setDraft(old=>({...old,steps}))} readonly={historical || saving} saved={!dirty ? saved : null} suggestedSteps={suggestedSteps}/>
      <details className="plan-conditions"><summary>Условия перехода</summary>
      <Readiness conditions={draft} stale={false} draft={dirty}/>
      {fields.map(([key, label, hint]) => <fieldset key={key} disabled={historical || saving}>
        <legend>{label}</legend>
        <label>Статус <select aria-label={`Статус: ${label}`} value={draft[key].status} onChange={event => setDraft(old => ({...old,[key]:{...old[key],status:event.target.value}}))}>
          {Object.entries(statuses).map(([value,text]) => <option key={value} value={value}>{text}</option>)}
        </select></label>
        <label>Сведения <textarea aria-label={`Сведения: ${label}`} placeholder={hint} required={draft[key].status === 'confirmed'} maxLength={400} rows={2}
          value={draft[key].detail} onChange={event => setDraft(old => ({...old,[key]:{...old[key],detail:event.target.value}}))}/></label>
      </fieldset>)}
      </details>
      {error && <p role="alert">{error}</p>}
      <div className="conditions-actions">
        {!historical && <button className="primary-btn" disabled={saving || conflict || (!dirty && !stale)}>{saving ? 'Сохраняем…' : 'Сохранить версию'}</button>}
        {dirty && !conflict && <button type="button" className="ghost-btn" disabled={saving} onClick={() => setDraft(saved?.conditions || empty())}>Отменить правки</button>}
        {conflict && <button type="button" className="ghost-btn" onClick={() => setRetry(n=>n+1)}>Сбросить черновик и загрузить версию</button>}
      </div>
    </form>
  </div>;
}
