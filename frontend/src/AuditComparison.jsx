import { useEffect, useState } from 'react';
import { apiFetch } from './api';

const filters = [
  ['all', 'Все изменения'], ['worse', 'Статус ухудшился'], ['improved', 'Статус улучшился'],
  ['added', 'Добавлены'], ['removed', 'Удалены'], ['details', 'Изменились данные, ОС или замечания'],
];
const statuses = { ready: 'Соответствует правилам', upgrade_required: 'Требует подготовки', blocked: 'Есть блокировки' };
const fields = { department: 'Подразделение', current_os: 'Установленная ОС', target_os: 'Целевая ОС', ram_gb: 'ОЗУ', cpu_cores: 'Ядра', disk_gb: 'Диск', installed_software: 'Список ПО' };

function reasonList(items) {
  return items.length ? <ul>{items.map(item => <li key={item}>{item}</li>)}</ul> : <p className="muted">Замечаний в этой проверке нет.</p>;
}

export default function AuditComparison({ audit, rows, onPick }) {
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState('all');
  const [input, setInput] = useState('');
  const [query, setQuery] = useState('');
  const [offset, setOffset] = useState(0);
  const [retry, setRetry] = useState(0);
  const [result, setResult] = useState(null);
  const requestKey = JSON.stringify([audit.id, kind, query, offset, retry]);
  const current = result?.key === requestKey ? result : null;

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    apiFetch(`/api/v1/audit/history/${audit.id}/comparison`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: controller.signal,
      body: JSON.stringify({ kind, search: query, offset, limit: 25 }),
    })
      .then(async response => {
        const data = await response.json();
        if (!response.ok) throw new Error(data.error?.message || 'Не удалось сравнить проверки.');
        if (!controller.signal.aborted) setResult({ key: requestKey, data });
      })
      .catch(error => {
        if (!controller.signal.aborted) setResult({ key: requestKey, error: error.message });
      });
    return () => controller.abort();
  }, [audit.id, kind, offset, open, query, requestKey]);

  const data = current?.data;
  return <details className="fleet-map audit-comparison" open={open} onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Что изменилось по рабочим местам <span>Относительно проверки №{audit.source}</span></summary>
    {open && <div className="comparison-content">
      <form className="comparison-filters" onSubmit={event => { event.preventDefault(); setQuery(input.trim()); setOffset(0); }}>
        <label>Изменения <select aria-label="Изменения" className="search" value={kind} onChange={event => { setKind(event.target.value); setOffset(0); }}>
          {filters.map(([key, label]) => <option value={key} key={key}>{label}</option>)}
        </select></label>
        <label>Номер места или подразделение <input className="search" value={input} onChange={event => setInput(event.target.value)} maxLength={100} /></label>
        <button className="ghost-btn">Найти</button>
      </form>
      {!current && <p role="status" className="muted">Сравниваем сохранённые проверки…</p>}
      {current?.error && <div className="inline-error" role="alert"><p>{current.error}</p><button type="button" onClick={() => setRetry(value => value + 1)}>Повторить</button></div>}
      {data && <>
        <p className="muted" role="status">Ухудшились: {data.counts.worse}. Улучшились: {data.counts.improved}. Найдено по фильтру: {data.matching}.</p>
        {data.rules_version !== data.source_rules_version && <p className="muted">Для этих проверок использовались разные версии правил. Тексты замечаний показаны отдельно по каждой проверке.</p>}
        {data.rows.length ? <ul className="comparison-list">{data.rows.map(row => {
          const station = rows.find(item => item.id === row.workstation_id);
          const oldGroup = row.department_before;
          const newGroup = row.department_after;
          const group = oldGroup && newGroup && oldGroup !== newGroup ? `${oldGroup} → ${newGroup}` : newGroup || oldGroup;
          return <li className="comparison-item" key={row.workstation_id}>
            <div><strong>{row.workstation_id}</strong><small>{group}</small></div>
            <div><span>{row.status_before === row.status_after
              ? statuses[row.status_before] || 'Нет оценки'
              : `${statuses[row.status_before] || '—'} → ${statuses[row.status_after] || '—'}`}</span>
              {row.changed_fields.length > 0 && <small>{row.changed_fields.map(field => fields[field]).join(', ')}</small>}
              {row.changed_fields.includes('target_os') && <small>{row.target_os_before} → {row.target_os_after}</small>}
            </div>
            {station && <button type="button" className="text-button" onClick={() => onPick(station)}>Карточка места</button>}
            <details className="comparison-reasons"><summary>Замечания до и после</summary><div>
              <section><h4>Проверка №{data.source_id}</h4>{row.kind === 'added' ? <p>Места ещё не было в реестре.</p> : reasonList(row.reasons_before)}</section>
              <section><h4>Проверка №{data.audit_id}</h4>{row.kind === 'removed' ? <p>Место удалено из реестра.</p> : reasonList(row.reasons_after)}</section>
            </div></details>
          </li>;
        })}</ul> : <p className="empty">По этому фильтру изменений нет.</p>}
        {data.matching > data.limit && <div className="comparison-pagination">
          <button className="ghost-btn" disabled={!data.offset} onClick={() => setOffset(data.offset - data.limit)}>Назад</button>
          <span>{data.offset + 1}–{data.offset + data.rows.length} из {data.matching}</span>
          <button className="ghost-btn" disabled={data.offset + data.limit >= data.matching} onClick={() => setOffset(data.offset + data.limit)}>Далее</button>
        </div>}
      </>}
    </div>}
  </details>;
}
