import { useEffect, useRef, useState } from 'react';
import { apiFetch } from '../api';
import Icon from '../Icon';
import InventoryPanel from './InventoryPanel';
import ChangeProposal from './ChangeProposal';
import ConditionsPanel from './ConditionsPanel';
import TurnSources from './TurnSources';
// Reused from Sinoniks workspace/file-drop.mjs (b879241).
import { registerFileDrop } from './file-drop.mjs';
import { request, diagramAuth } from './client';
import { DiagramViewer } from './DiagramViewer';
import { draftKey, readDraft, saveDraft as writeDraft, removeDraft } from './clarificationDraft';

const suggestions = [
  ['Переход подразделения', 'Помоги подготовить переход бухгалтерии на отечественную ОС и офис. Сначала уточни условия и покажи схему.'],
  ['Проверка программ', 'Помоги разобраться, какие программы и рабочие сценарии нужно проверить перед переходом.'],
  ['План и зависимости', 'Составим план миграции отдела: какие сведения нужны, какие проверки выполнить и в каком порядке?'],
];
const emptyDraft = () => ({ values: {}, selected: {}, unknowns: {}, other: {}, freeText: {} });

function Questions({ questions, owner, chat, revision, onSend, busy }) {
  const key = draftKey(String(owner), chat, 'migration', revision);
  const [draft, setDraft] = useState(() => readDraft(key) || emptyDraft());
  useEffect(() => { writeDraft(key, draft); }, [draft, key]);
  const update = (type, path, value) => setDraft(old => ({ ...old, [type]: { ...old[type], [path]: value } }));
  const answered = questions.some(q => draft.selected['/' + q.id]?.length || draft.freeText['/' + q.id]?.trim() || draft.unknowns['/' + q.id]);
  const [formError, setFormError] = useState('');
  const submit = async event => {
    event.preventDefault();
    const replies = questions.map(q => {
      const path = '/' + q.id;
      const reply = [draft.selected[path]?.join(', '), draft.freeText[path]?.trim(), draft.unknowns[path] ? 'Пока не знаю — оставь условие неизвестным' : ''].filter(Boolean).join('. ');
      return reply ? `${q.text}\n${reply}` : '';
    }).filter(Boolean).join('\n\n');
    const text = replies ? `Ответы на уточнения:\n\n${replies}` : '';
    if (text.length > 6000) { setFormError('Ответы слишком длинные. Сократите свободные поля и отправьте форму ещё раз.'); return; }
    if (text && await onSend(text)) removeDraft(key);
  };
  return <form className="clarifications" onSubmit={submit}>
    <p className="muted">Можно выбрать несколько вариантов или ответить своими словами.</p>
    {questions.map(q => {
      const path = '/' + q.id;
      return <fieldset key={q.id}><legend>{q.text}</legend>
        <div className="question-options">{q.options.map(option => <label key={option}><input type="checkbox" checked={draft.selected[path]?.includes(option) || false} onChange={e => update('selected', path, e.target.checked ? [...(draft.selected[path] || []), option] : (draft.selected[path] || []).filter(item => item !== option))}/><span>{option}</span></label>)}</div>
        <label className="answer-label" htmlFor={`answer-${q.id}`}>Ваш ответ</label><textarea id={`answer-${q.id}`} rows={2} value={draft.freeText[path] || ''} onChange={e => update('freeText', path, e.target.value)} placeholder="Добавить условия…" maxLength={1500}/>
        <label className="unknown-option"><input type="checkbox" checked={draft.unknowns[path] || false} onChange={e => update('unknowns', path, e.target.checked)}/>Пока не знаю</label>
      </fieldset>;
    })}
    {formError && <p className="inline-error" role="alert">{formError}</p>}
    <button className="primary-btn" disabled={!answered || busy}>Отправить ответы<Icon name="arrow"/></button>
  </form>;
}

// Adapted from Sinoniks ProjectClarifications: revision-scoped drafts and a
// single structured answer submission. ALROSA opens it in a native dialog.
function ClarificationWindow({ autoOpen, ...props }) {
  const [open, setOpen] = useState(false);
  const dialog = useRef(null);
  const opener = useRef(null);
  useEffect(() => { if (autoOpen) setOpen(true); }, [autoOpen]);
  useEffect(() => {
    const element = dialog.current;
    if (open && !element.open) element.showModal();
    if (!open && element.open) element.close();
  }, [open]);
  return <div className="clarification-entry">
    <p>Чтобы продолжить план, нужно уточнить {props.questions.length === 1 ? 'одно условие' : `${props.questions.length} условия`}.</p>
    <button ref={opener} className="ghost-btn" disabled={props.busy} onClick={() => setOpen(true)}>Заполнить форму уточнений<Icon name="arrow"/></button>
    <dialog ref={dialog} className="clarification-dialog" aria-labelledby={`questions-title-${props.revision}`} onCancel={() => setOpen(false)} onClose={() => {setOpen(false);opener.current?.focus();}}>
      <header className="clarification-dialog-header"><h2 id={`questions-title-${props.revision}`}>Уточним условия перехода</h2><button className="icon-button" aria-label="Закрыть форму уточнений" onClick={() => setOpen(false)}><Icon name="close"/></button></header>
      <div className="clarification-dialog-body"><Questions {...props} onSend={text => {setOpen(false);return props.onSend(text);}}/></div>
    </dialog>
  </div>;
}

export default function Assistant({ owner, fleet = [], onAuditChanged, currentSessionId, auditSessions, onUpload, canEdit, uploading }) {
  const [status, setStatus] = useState(null);
  const [chats, setChats] = useState([]);
  const [active, setActive] = useState(null);
  const [turns, setTurns] = useState([]);
  const [draft, setDraft] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState('');
  const [mobileView, setMobileView] = useState('dialogue');
  const [attachAudit, setAttachAudit] = useState(false);
  const [context, setContext] = useState(null);
  const [register, setRegister] = useState({audit_id:null,rows:[]});
  const [sideView, setSideView] = useState('inventory');
  const [dragging, setDragging] = useState(false);
  const [questionTurn, setQuestionTurn] = useState('');
  const abort = useRef(null);
  const bottom = useRef(null);
  const composer = useRef(null);
  const activeRef = useRef(null);
  const workspace = useRef(null);
  const selectedChat = chats.find(chat => chat.id === active);
  const diagrams = turns.filter(turn => turn.response?.diagram);
  const selectedRevision = diagrams.find(turn => turn.id === revision) || diagrams.at(-1);
  const latest = turns.at(-1);
  const hasSide = Boolean(active || selectedRevision || register.rows.length);
  const storageKey = `alrosa-conversation:${owner}`;

  const loadRegister = async id => { const data = await request(`/conversations/${id}/inventory`); if(activeRef.current === id) setRegister(data); };
  const open = async id => {
    setError(''); setLoading(true); activeRef.current = id;
    try {
      const data = await request(`/conversations/${id}`);
      if (activeRef.current !== id) return;
      setActive(id); setTurns(data.turns); setContext(data.audit_context);
      void loadRegister(id).catch(failure => setError(failure.message));
      setChats(old => old.map(chat => chat.id === id ? data.conversation : chat));
      sessionStorage.setItem(storageKey, id); setRevision('');
    } catch (failure) { setError(failure.message); }
    finally { setLoading(false); }
  };

  useEffect(() => {
    let live = true;
    Promise.all([request('/status'), request('/conversations')]).then(([connection, list]) => {
      if (!live) return;
      setStatus(connection); setChats(list);
      const saved = sessionStorage.getItem(storageKey);
      if (saved && list.some(chat => chat.id === saved)) void open(saved);
      else setLoading(false);
    }).catch(failure => { if (live) { setError(failure.message); setLoading(false); } });
    return () => { live = false; abort.current?.abort(); };
  }, [owner]);

  useEffect(() => {
    if (!active) setRegister({audit_id:attachAudit ? currentSessionId : null, rows:attachAudit ? fleet.map(row => ({workstation_id:row.id,department:row.department,user_fullname:row.user,current_os:row.os,ram_gb:row.ram,cpu_cores:row.cores,disk_gb:row.disk,installed_software:row.installed || []})) : []});
  }, [fleet, currentSessionId, active, attachAudit]);

  const handleUpload = async file => {
    if (!file || busy || uploading || !canEdit) return;
    if (!/\.(csv|xlsx)$/i.test(file.name)) { setError('Выберите один реестр в формате CSV или XLSX.'); return; }
    const auditId = await onUpload(file);
    if (!auditId) return;
    setAttachAudit(true); setSideView('inventory');
    if (active) {
      try { await request(`/conversations/${active}/audit`, {method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_base_audit_id:auditId})}); await open(active); }
      catch(failure) { setError(failure.message); }
    }
  };
  useEffect(() => registerFileDrop(workspace.current, {
    onActive: setDragging,
    isAvailable: () => canEdit && !busy && !uploading,
    onFiles: files => {
      if (files.length !== 1) { setError('Перетащите один реестр CSV или XLSX.'); return; }
      void handleUpload(files[0]);
    },
  }), [canEdit, busy, uploading, active, onUpload]);
  const applied = async id => { await onAuditChanged(id); await open(active); setSideView('inventory'); };

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: 'instant', block: 'end' });
  }, [turns, busy]);

  useEffect(() => {
    if (!active || busy || !turns.some(turn => turn.status === 'pending')) return;
    const timer = setInterval(async () => {
      try {
        const data = await request(`/conversations/${active}`);
        if (activeRef.current === active) setTurns(data.turns);
      } catch { /* The next explicit reload exposes errors without discarding the thread. */ }
    }, 3000);
    return () => clearInterval(timer);
  }, [active, busy, turns]);

  const fresh = () => {
    if (busy) return;
    activeRef.current = null; setActive(null); setTurns([]); setContext(null); setError('');
    setRevision(''); setSideView('inventory'); setMobileView('dialogue'); sessionStorage.removeItem(storageKey);
    setAttachAudit(false); composer.current?.focus();
  };

  const send = async (text, cloudTask = null) => {
    if (!text.trim() || busy || !status?.configured) return;
    setBusy(true); setError(''); if (!cloudTask) setDraft('');
    const controller = new AbortController(); abort.current = controller;
    let chatId = active;
    try {
      if (!chatId) {
        const chat = await request('/conversations', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ title: text.trim().slice(0, 80), audit_session_id: attachAudit ? currentSessionId : null }), signal: controller.signal });
        chatId = chat.id; activeRef.current = chatId;
        setActive(chatId); setChats(old => [chat, ...old]); sessionStorage.setItem(storageKey, chatId);
      }
      const requestId = crypto.randomUUID();
      const pending = { id: requestId, request_id: requestId, prompt: text, status: 'pending' };
      setTurns(old => [...old, pending]);
      const result = await request(`/conversations/${chatId}/turns`, { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ request_id: requestId, message: text, cloud_task: cloudTask }), signal: controller.signal });
      if (activeRef.current !== chatId) return;
      setTurns(old => old.map(turn => turn.id === requestId ? result : turn));
      if (result.status === 'failed') setError('Модель не смогла завершить ответ. Сообщение сохранено; можно повторить запрос.');
      if (result.response?.diagram) { setRevision(result.id); setSideView('diagram'); }
      if (result.response?.questions?.length && !result.response?.changes?.length) setQuestionTurn(result.id);
      return result.status === 'succeeded';
    } catch (failure) {
      if (failure.name === 'AbortError') setError('Ожидание остановлено. Запрос может ещё завершаться на сервере — обновите диалог.');
      else { setError(failure.message); if (!cloudTask) setDraft(text); }
      if (chatId) {
        try { const data = await request(`/conversations/${chatId}`); if (activeRef.current === chatId) setTurns(data.turns); } catch { /* Keep locally visible input. */ }
      }
    } finally { setBusy(false); abort.current = null; }
  };

  const download = async () => {
    try {
      const response = await apiFetch(`/api/v1/assistant/conversations/${active}/diagram/${selectedRevision.id}?download=true`);
      if (!response.ok) throw new Error('Не удалось скачать схему. Попробуйте ещё раз');
      const url = URL.createObjectURL(await response.blob()); const link = document.createElement('a');
      link.href = url; link.download = 'migration.drawio'; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (failure) { setError(failure.message); }
  };

  return <div ref={workspace} className={`assistant-workspace ${hasSide ? 'with-diagram' : ''} view-${mobileView}`}>
    {dragging && <div className="register-drop-hint" role="status">{canEdit && !busy && !uploading ? 'Отпустите один реестр CSV или XLSX' : 'Загрузка сейчас недоступна'}</div>}
    <div className="dialogue-column">
      <div className="dialogue-toolbar">
        <label className="sr-only" htmlFor="conversation">Сохранённый диалог</label>
        <select id="conversation" value={active || ''} onChange={e => e.target.value ? open(e.target.value) : fresh()} disabled={busy || uploading}>
          <option value="">Новый план перехода</option>{chats.map(chat => <option key={chat.id} value={chat.id}>{chat.title}</option>)}
        </select>
        <button className="icon-button" aria-label="Новый диалог" title="Новый диалог" onClick={fresh} disabled={busy || uploading}><Icon name="plus"/></button>
        <span className="connection-state">{status ? (status.mode === 'local_model' ? 'Модель внутри контура' : 'Офлайн-режим') : 'Подключаем…'}</span>
      </div>
      {hasSide && <div className="mobile-workspace-tabs"><button aria-pressed={mobileView === 'dialogue'} onClick={() => setMobileView('dialogue')}>Диалог</button><button aria-pressed={mobileView === 'diagram'} onClick={() => setMobileView('diagram')}>Результаты</button></div>}
      <div className="dialogue-stream" aria-busy={loading}>
        {loading ? <div className="chat-skeleton" role="status" aria-label="Загружаем диалоги"><span/><span/><span/></div> : !turns.length && <div className="assistant-empty">
          <div className="assistant-sign"><Icon name="chat"/></div>
          <h2>С чего начнём переход?</h2>
          <p>Расскажите о подразделении и программах. Вместе уточним условия, разберём ограничения и построим схему перехода.</p>
          <div className="suggestion-list">{suggestions.map(([title, prompt]) => <button key={title} onClick={() => { setDraft(prompt); composer.current?.focus(); }}><span>{title}</span><Icon name="arrow"/></button>)}</div>
          <p className="start-note">Можно начать без реестра. Оценка рабочих мест появится после его загрузки и проверки.</p>
        </div>}
        {turns.map(turn => <div className="dialogue-turn" key={turn.id}>
          <div className="user-message"><span className="sr-only">Вы:</span>{turn.prompt}</div>
          {turn.response && <article className="assistant-message"><div className="message-author">Ассистент миграции</div><div className="answer-prose">{turn.response.message}</div>
            <TurnSources chatId={active} turn={turn}/>
            {turn.response.actions.length > 0 && <div className="answer-actions"><h3>Следующие действия</h3><ul>{turn.response.actions.map((action, index) => <li key={index}>{action}</li>)}</ul></div>}
            {turn.response.unknowns.length > 0 && <details className="unknown-details"><summary>Что ещё нужно выяснить · {turn.response.unknowns.length}</summary><ul>{turn.response.unknowns.map((text, index) => <li key={index}>{text}</li>)}</ul></details>}
            {turn.response.changes?.length > 0 && <ChangeProposal chatId={active} turn={turn} canEdit={canEdit} onApplied={applied}/>}
            {turn.response.questions.length > 0 && latest?.id === turn.id && <ClarificationWindow key={turn.id} autoOpen={questionTurn === turn.id} questions={turn.response.questions} owner={owner} chat={active} revision={turn.id} onSend={send} busy={busy}/>}
          </article>}
          {turn.status === 'failed' && <div className="turn-error"><span>Ответ не завершён. Сообщение сохранено.</span><button onClick={() => send(turn.prompt)} disabled={busy}>Повторить запрос</button></div>}
        </div>)}
        {(busy || turns.some(turn => turn.status === 'pending')) && <p className="answer-progress" role="status"><span/>Разбираем условия и готовим ответ…</p>}
        <div ref={bottom}/>
      </div>
      <div className="composer-area">
        {error && <div role="alert" className="inline-error"><p>{error}</p>{active && <button onClick={() => open(active)} disabled={busy}>Обновить диалог</button>}</div>}
        {status?.mode === 'offline' && <p className="context-note">Офлайн доступны схемы, формы уточнений и команды для ОЗУ, диска и числа ядер.</p>}
        {status?.cloud_available && <div className="cloud-action"><button type="button" className="ghost-btn" disabled={busy || uploading} onClick={() => void send('Запросить общие рекомендации по переходу', 'plan')}>Общие рекомендации через API</button><p className="context-note">В API уйдёт только общая категория готовности. Реестр и переписка останутся здесь.</p></div>}
        <div className="audit-attachment"><Icon name="file"/>{selectedChat ? <span>{selectedChat.audit_session_id ? `Подключён аудит №${selectedChat.audit_session_id}` : 'Диалог без реестра'}</span> : currentSessionId ? <label><input type="checkbox" checked={attachAudit} onChange={e => setAttachAudit(e.target.checked)}/>Использовать последний аудит · {auditSessions.find(a => a.id === currentSessionId)?.filename || `№${currentSessionId}`}</label> : <span>Реестр не подключён</span>}
          {canEdit && <label className="attachment-upload">{uploading ? 'Загружаем…' : 'Загрузить реестр'}<input type="file" accept=".csv,.xlsx" aria-label="Прикрепить реестр CSV или XLSX" onChange={event => {const file = event.target.files[0]; event.target.value = ''; void handleUpload(file);}} disabled={busy || uploading}/></label>}
        </div>
        {context?.summary && <p className="context-note">По сохранённой проверке: {context.summary.total} мест. Полноту данных и совместимость нужно подтвердить.</p>}
        <form className="message-composer" onSubmit={e => { e.preventDefault(); void send(draft); }}>
          <label className="sr-only" htmlFor="migration-message">Задача миграции</label>
          <textarea ref={composer} id="migration-message" rows={3} placeholder="Какое подразделение и какие задачи вы хотите перенести?" value={draft} onChange={e => setDraft(e.target.value)} maxLength={6000} onKeyDown={e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); void send(draft); } }}/>
          <div className="composer-controls"><span>Ctrl + Enter · отправить</span>{busy ? <button type="button" className="ghost-btn" onClick={() => abort.current?.abort()}>Прекратить ожидание</button> : <button className="send-button" aria-label="Отправить сообщение" disabled={!draft.trim() || !status?.configured || uploading}><Icon name="send"/></button>}</div>
        </form>
        <p className="assistant-footnote">Правки реестра применяются после вашего подтверждения. Исходный снимок сохраняется.</p>
      </div>
    </div>
    {hasSide && <aside className="diagram-column" aria-label="Реестр и схема перехода">
      <div className="result-tabs"><button aria-pressed={sideView === 'inventory'} disabled={!register.rows.length} onClick={() => setSideView('inventory')}>Реестр · {register.rows.length}</button><button aria-pressed={sideView === 'diagram'} disabled={!selectedRevision} onClick={() => setSideView('diagram')}>Схема перехода</button>{active && <button aria-pressed={sideView === 'conditions'} onClick={() => setSideView('conditions')}>Условия перехода</button>}</div>
      {active && <div hidden={sideView !== 'conditions'}><ConditionsPanel key={`${active}:${selectedChat?.audit_session_id ?? ''}`} chatId={active}/></div>}
      {sideView === 'inventory' && <InventoryPanel rows={register.rows} auditId={register.audit_id} onPrompt={text => {setDraft(text);setMobileView('dialogue');composer.current?.focus();}}/>}
      {sideView === 'diagram' && selectedRevision && <>
        <div className="diagram-heading"><div><h2>Схема перехода</h2><p>Карта связывает результаты проверки с действиями. В меню «Вид» — очереди, препятствия и подразделения.</p></div><button className="ghost-btn" onClick={download}>Скачать draw.io</button></div>
        <label className="revision-select">Версия схемы<select value={selectedRevision.id} onChange={e => setRevision(e.target.value)}>{diagrams.map((turn, index) => <option key={turn.id} value={turn.id}>Версия {index + 1} · {turn.response.diagram.title}</option>)}</select></label>
        <DiagramViewer auth={diagramAuth} chatId={active} revisionId={selectedRevision.id} onExpired={() => location.reload()}/>
      </>}
    </aside>}
  </div>;
}
