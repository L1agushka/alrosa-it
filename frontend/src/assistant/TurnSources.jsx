import { useEffect, useState } from 'react';
import Icon from '../Icon';
import { request } from './client';

// Lazy source disclosures adapted from Sinoniks workspace/AnswerSources.tsx (b879241).
function SourceLabel({ icon, title, location }) {
  return <summary className="source-chip">
    <Icon name={icon}/>
    <span className="source-name" title={title}>{title}</span>
    {location && <small>{location}</small>}
    <Icon name="chevron" className="source-chevron"/>
  </summary>;
}

export default function TurnSources({ chatId, turn }) {
  const [open, setOpen] = useState(false);
  const [source, setSource] = useState(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const auditId = turn.base_audit_id;
  useEffect(() => {
    if (!open || !auditId || !chatId) return;
    setError('');
    const controller = new AbortController();
    request(`/conversations/${chatId}/turns/${turn.id}/source`, {signal:controller.signal}).then(data => {
      if (controller.signal.aborted) return;
      if (data.audit_id !== auditId) throw new Error('Версия источника не совпала с ответом.');
      setSource(data); setError('');
    }).catch(failure => { if (!controller.signal.aborted) {setSource(null);setError(failure.message);} });
    return () => controller.abort();
  }, [open, auditId, chatId, turn.id, retry]);

  if (!auditId && !turn.response.facts?.length && !turn.material_sources?.length) return null;
  return <section className="turn-sources" aria-label="Источники ответа">
  <h3>Источники ответа</h3>
  <div className="source-list">
  {(auditId || turn.response.facts?.length>0) && <details className="answer-source" onToggle={event => setOpen(event.currentTarget.open)}>
    <SourceLabel icon={auditId ? 'report' : 'chat'} title={auditId ? 'Реестр ответа' : 'Сведения из диалога'}
      location={auditId ? `Проверка №${auditId}` : undefined}/>
    <div className="source-content">
    {open && auditId && <section aria-label="Сохранённая сводка проверки">
      {!source && !error && <p role="status">Загружаем сводку…</p>}
      {error && <p role="alert">{error} <button className="text-button" onClick={() => setRetry(value => value+1)}>Повторить</button></p>}
      {source && <><p>Версия правил {source.rules_version}</p>
        {source.target_os_breakdown?.length ? <ul aria-label="Целевые ОС проверки">{source.target_os_breakdown.map(({name, count}) => (
          <li key={name}>{name} · {count} АРМ</li>
        ))}</ul> : <p>ОС по умолчанию — {source.target_os}</p>}{source.summary &&
        <p>{source.summary.total} мест: {source.summary.ready} соответствуют правилам, {source.summary.upgrade_required} требуют подготовки, {source.summary.blocked} с блокировкой.</p>}</>}
    </section>}
    {turn.response.facts?.length > 0 && <><p>Что ассистент учёл из диалога</p><ul>{turn.response.facts.map((fact,index) => <li key={index}>{fact}</li>)}</ul></>}
    </div>
  </details>}
  {turn.material_sources?.map((item,index) => <details className="answer-source" key={`${item.id}:${item.line}:${index}`}>
    <SourceLabel icon="file" title={item.name} location={`Строка ${item.line}`}/>
    <div className="source-content">
      <blockquote>{item.excerpt}</blockquote>
      <small>Версия {item.digest.slice(0,8)}</small>
    </div>
  </details>)}
  </div>
  </section>;
}
