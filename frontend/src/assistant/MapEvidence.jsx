import {useEffect, useState} from 'react';
import {apiFetch} from '../api';
import {request} from './client';

const labels = {
  ready: 'Соответствуют правилам',
  upgrade_required: 'Требуют подготовки',
  blocked: 'С ограничениями',
};

export default function MapEvidence({chatId, turnId, status, activeAudit, canEdit, onDraft, onShowWorkstation}) {
  const [department, setDepartment] = useState('');
  const [reason, setReason] = useState('');
  const [state, setState] = useState(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const [impact, setImpact] = useState(null);
  const [comparison, setComparison] = useState(null);
  useEffect(() => {
    const controller = new AbortController();
    const query = new URLSearchParams({status});
    if (department) query.set('department', department);
    if (reason) query.set('reason', reason);
    request(`/conversations/${chatId}/diagram/${turnId}/evidence?${query}`, {signal:controller.signal})
      .then(data => { if (!controller.signal.aborted) setState(data); })
      .catch(e => { if (!controller.signal.aborted) setError(e.message); });
    return () => controller.abort();
  }, [chatId, turnId, status, department, reason, retry]);

  function filter(setter, value) {
    setError('');
    setComparison(null);
    setImpact(null);
    setter(value);
  }

  async function compare(id) {
    setComparison({id});
    try {
      const response = await apiFetch(`/api/v1/audit/history/${state.audit_id}/comparison`, {
        method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({search:id}),
      });
      if (!response.ok) throw new Error('Не удалось открыть исходную проверку.');
      const data = await response.json();
      setComparison(current => current?.id === id ? {...current, row:data.rows.find(row => row.workstation_id === id) || null, before:data.source_id} : current);
    } catch (failure) {
      setComparison(current => current?.id === id ? {...current, error:failure.message} : current);
    }
  }

  async function simulate(row, issue) {
    const software = issue.split(' · ')[0];
    setImpact({id:row.id});
    try {
      const query = new URLSearchParams({department:row.department, software});
      const data = await request(`/conversations/${chatId}/diagram/${turnId}/rule-impact?${query}`);
      setImpact(current => current?.id === row.id ? {...data, id:row.id, software} : current);
    } catch (failure) {
      setImpact(current => current?.id === row.id ? {id:row.id, error:failure.message} : current);
    }
  }

  const queryMatches = state?.department === department && state?.reason === reason;
  return <section className="map-evidence" aria-label="Данные выбранной ветки">
    <h3>{labels[status]}</h3>
    {error ? <div role="alert"><p>{error}</p><button type="button" className="ghost-btn" onClick={() => {setError(''); setRetry(n => n + 1);}}>Повторить</button></div> : !state ? <p role="status">Загружаем сохранённую проверку…</p> : <>
      <p>Проверка №{state.audit_id}, правила v{state.rules_version}{queryMatches && ` · ${state.count} мест`}</p>
      <label>Подразделение <select className="search" value={department} onChange={e => {filter(setDepartment,e.target.value); setReason('');}}>
        <option value="">Все подразделения</option>
        {state.departments.map(item => <option key={item.name} value={item.name}>{item.name} ({item.count})</option>)}
      </select></label>
      {state.reasons.length > 0 && <label>Замечание по ПО <select className="search" value={reason} onChange={e => filter(setReason,e.target.value)}>
        <option value="">Все замечания</option>
        {state.reasons.map(item => <option key={item.message} value={item.message}>{item.message.split(' · ')[0]} ({item.count})</option>)}
      </select></label>}
      {queryMatches ? <ul className="map-stations">{state.workstations.map(row => <li key={row.id}>
        <details><summary><strong>{row.id}</strong> <span>{row.department}</span></summary>
          {[...row.hardware,...row.software].length > 0
            ? <ul>{[...row.hardware,...row.software].map((issue,i) => <li key={i}>{issue}</li>)}</ul>
            : <p>В сохранённой оценке замечаний нет.</p>}
          <button type="button" className="ghost-btn" onClick={() => onShowWorkstation(row.id)}>Открыть на схеме</button>
          {row.software.length > 0 && activeAudit && canEdit && <button className="ghost-btn" type="button" onClick={() => {
            const name = row.software[0].split(' · ')[0].replace(/[«»"\r\n]/g, '').slice(0,74);
            onDraft(`Добавь шаг «Проверить ${name} на целевой ОС». Ответственный: ИТ подразделения. Критерий: Подтвердить рабочий сценарий или согласовать замену`);
          }}>Предложить проверку ПО в плане</button>}
          {canEdit && row.department && row.software.length > 0 && <button type="button" className="ghost-btn"
            onClick={() => void simulate(row, reason || row.software[0])}>Оценить эффект разрешающего правила</button>}
          {impact?.id === row.id && <div aria-live="polite">{impact.error || (impact.after ?
            <><p>Сценарий для {impact.software} · {impact.matched} мест. Правила и проверка сохранены без правок.</p>
              <ul>{Object.entries(labels).map(([key,label]) => <li key={key}>{label}: {impact.before[key] || 0} → {impact.after[key] || 0}</li>)}</ul></>
            : <p>Рассчитываем сценарий…</p>)}</div>}
          {state.source_audit_id && <button type="button" className="ghost-btn" onClick={() => void compare(row.id)}>Сравнить с исходной проверкой</button>}
          {comparison?.id === row.id && <div aria-live="polite">{comparison.error || (comparison.row ?
            <><p>До, проверка №{comparison.before}: {comparison.row.reasons_before.join(' · ') || 'без замечаний'}</p>
              <p>После, проверка №{state.audit_id}: {comparison.row.reasons_after.join(' · ') || 'без замечаний'}</p></>
            : comparison.row === null ? <p>Изменений по этому месту нет.</p> : <p>Загружаем сравнение…</p>)}</div>}
        </details>
      </li>)}</ul> : <p role="status">Обновляем список…</p>}
      {queryMatches && state.count > state.workstations.length && <p>Первые {state.workstations.length} мест. Выберите отдел или замечание, чтобы сузить список.</p>}
      {queryMatches && state.count === 0 && <p>Рабочих мест по этому фильтру нет.</p>}
    </>}
  </section>;
}
