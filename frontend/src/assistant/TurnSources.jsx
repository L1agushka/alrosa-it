import { useEffect, useState } from 'react';
import { DocumentView } from './ChatExtras';
import Icon from '../Icon';
import { request } from './client';

// Lazy source disclosures adapted from Sinoniks workspace/AnswerSources.tsx (b879241).
function SourceLabel({ title, description = title }) {
  const extension = title.match(/\.[a-z0-9]{1,8}$/i)?.[0] || '';
  return <summary className="source-chip" title={description} aria-label={description}>
    <Icon name="paperclip"/>
    <span className="source-name">{title.slice(0, title.length - extension.length)}</span>
    {extension && <span className="source-extension">{extension}</span>}
  </summary>;
}

function groupDocuments(sources) {
  const files = new Map();
  for (const item of sources ?? []) {
    const key = JSON.stringify([item.id, item.name, item.digest]);
    if (!files.has(key)) files.set(key, []);
    files.get(key).push(item);
  }
  return Array.from(files.entries());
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
  <div className="source-list">
  {(auditId || turn.response.facts?.length>0) && <details className="answer-source" onToggle={event => setOpen(event.currentTarget.open)}>
    <SourceLabel title={auditId ? `Реестр №${auditId}` : 'Из диалога'}
      description={auditId ? `Реестр ответа · проверка №${auditId}` : 'Сведения из диалога'}/>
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
  {groupDocuments(turn.material_sources).map(([key, fragments]) => (
    <details className="answer-source" key={key}>
      <SourceLabel title={fragments[0].name}/>
      <div className="source-content">
        {fragments.map((item, index) => (
          <blockquote key={index}>
            <small>Строка {item.line} · версия {item.digest.slice(0,8)}</small>
            <span>{item.excerpt}</span>
            <DocumentView chatId={chatId} item={item}/>
          </blockquote>
        ))}
      </div>
    </details>
  ))}
  </div>
  </section>;
}
