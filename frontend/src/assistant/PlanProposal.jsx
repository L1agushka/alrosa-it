import {useEffect, useState} from 'react';
import {request} from './client';

const labels = {
  target: 'Целевая среда', software: 'ПО', workflows: 'Рабочие сценарии',
  peripherals: 'Периферия', integrations: 'Интеграции',
};

export default function PlanProposal({chatId, turnId, canEdit, onSaved}) {
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(0);
  const path = `/conversations/${chatId}/plan-proposals/${turnId}`;
  useEffect(() => {
    const controller = new AbortController();
    request(path, {signal:controller.signal})
      .then(data => { if (!controller.signal.aborted) setPreview(data); })
      .catch(e => { if (!controller.signal.aborted) setError(e.message); });
    return () => controller.abort();
  }, [path, retry]);

  async function confirm() {
    setBusy(true);
    try {
      const data = await request(path, {method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({expected_revision:preview.revision, expected_audit_id:preview.audit_id})});
      setPreview(data);
      onSaved();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const proposal = preview?.receipt?.proposal || preview?.proposal;
  return <section className="plan-proposal" aria-label="Предложение по плану">
    <h3>{preview?.receipt ? 'План обновлён' : 'Проверьте правку плана'}</h3>
    {error && <div role="alert"><p>{error}</p><button className="ghost-btn" type="button" onClick={() => {setError(''); setPreview(null);setRetry(n=>n+1);}}>Обновить предпросмотр</button></div>}
    {!preview && !error && <p role="status">Загружаем предпросмотр…</p>}
    {preview?.receipt && <p role="status">Проверка №{preview.receipt.audit_id} · план v{preview.receipt.previous_revision} → v{preview.receipt.revision}.</p>}
    {proposal?.step && <dl><dt>Шаг</dt><dd>{proposal.step.title}</dd>
      {proposal.step.owner && <><dt>Ответственный</dt><dd>{proposal.step.owner}</dd></>}
      {proposal.step.criteria && <><dt>Критерий завершения</dt><dd>{proposal.step.criteria}</dd></>}
    </dl>}
    {proposal?.condition && <dl><dt>{labels[proposal.condition.field]}</dt>
      {preview.before?.detail && <dd>Сейчас: {preview.before.detail}</dd>}
      <dd>Нужно проверить: {proposal.condition.detail}</dd></dl>}
    {preview && !preview.receipt && canEdit && <button type="button" className="primary-btn" disabled={busy || Boolean(error)} onClick={() => void confirm()}>
      {busy ? 'Сохраняем…' : 'Подтвердить правку плана'}</button>}
  </section>;
}
