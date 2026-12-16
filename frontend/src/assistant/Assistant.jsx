import { useEffect, useEffectEvent, useRef, useState } from 'react';
import { budgetHint } from '../scenarioOptions.mjs';
import { apiFetch } from '../api';
import {AnswerText, CopyAnswer, Chats} from './ChatExtras';
import Icon from '../Icon';
import InventoryPanel from './InventoryPanel';
import ChangeProposal from './ChangeProposal';
import ConditionsPanel from './ConditionsPanel';
import TurnSources from './TurnSources';
import { AttachmentDialog, AttachmentTray } from './ChatAttachments';
import { checkDocuments } from './documents.mjs';
import MaterialsPanel from './MaterialsPanel';
// Reused from Sinoniks workspace/file-drop.mjs (b879241).
import { registerFileDrop } from './file-drop.mjs';
import { request, diagramAuth, streamAnswer } from './client';
import { randomId } from './requestId';
import MapEvidence from './MapEvidence';
import PlanProposal from './PlanProposal';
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
    const entries = questions.flatMap(q => {
      const path = '/' + q.id;
      const reply = draft.unknowns[path] ? 'Пока не знаю' : [draft.selected[path]?.join(', '), draft.freeText[path]?.trim()].filter(Boolean).join('. ');
      return reply ? [[q,reply]] : [];
    });
    if (entries.some(([,reply])=>reply.length>1500)) {setFormError('Для одного ответа доступно до 1500 символов.');return;}
    const text = entries.length ? `Ответы на уточнения:\n\n${entries.map(([question,reply])=>`${question.text}\n${reply}`).join('\n\n')}` : '';
    if (text.length > 6000) { setFormError('Ответы слишком длинные. Сократите свободные поля и отправьте форму ещё раз.'); return; }
    const answers = Object.fromEntries(entries.map(([question,reply])=>[question.id,reply]));
    if (text && await onSend(text,{turn_id:revision,answers})) removeDraft(key);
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

export default function Assistant({ onBudget, handoff, owner, onAuditChanged, currentSessionId, auditSessions, onUpload, canEdit, uploading, showcase, onPrivacySettings }) {
  const [status, setStatus] = useState(null);
  const [chats, setChats] = useState([]);
  const [active, setActive] = useState(null);
  const [turns, setTurns] = useState([]);
  const [draft, setDraft] = useState(handoff?.prompt || '');
  const [showChats,setShowChats]=useState(false);
  const [scrolled,setScrolled]=useState(false);
  const [allowOld,setAllowOld]=useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState('');
  const [inlineRevision, setInlineRevision] = useState(undefined);
  const [mapSelection, setMapSelection] = useState(null);
  const [resultsOpen, setResultsOpen] = useState(false);
  const [animatedAnswer, setAnimatedAnswer] = useState(null);
  const [draftAuditId, setDraftAuditId] = useState(handoff?.id ?? null);
  const [auditToAttach, setAuditToAttach] = useState('');
  const [attaching, setAttaching] = useState(false);
  const [planRefresh, setPlanRefresh] = useState(0);
  const [register, setRegister] = useState({audit_id:null,rows:[]});
  const [sideView, setSideView] = useState('inventory');
  const [planView, setPlanView] = useState('steps');
  const [transferTurn, setTransferTurn] = useState(null);
  const [materialsOpen, setMaterialsOpen] = useState(false);
  const [documents, setDocuments] = useState([]);
  const [feedback,setFeedback]=useState({});
  const [lastContext,setLastContext]=useState(null);
  const [options,setOptions]=useState(()=>{try{return JSON.parse(sessionStorage.getItem('context:'+owner)) || {}}catch{return {}}});
  const [progress, setProgress] = useState('');
  const [materialsRevision, setMaterialsRevision] = useState(0);
  const [dragging, setDragging] = useState(false);
  const abort = useRef(null);
  const bottom = useRef(null);
  const composer = useRef(null);
  const activeRef = useRef(null);
  const workspace = useRef(null);
  const resultsToggle = useRef(null);
  const resultsPanel = useRef(null);
  const selectedChat = chats.find(chat => chat.id === active);
  const diagrams = turns.filter(turn => turn.response?.diagram);
  const diagramVersions = new Map(diagrams.map((turn, index) => [turn.id, index + 1]));
  const expandedDiagram = inlineRevision === undefined ? diagrams.at(-1)?.id : inlineRevision;
  const selectedRevision = diagrams.find(turn => turn.id === revision) || diagrams.at(-1);
  const mapWorkstation = mapSelection?.turnId === selectedRevision?.id ? mapSelection?.workstation : undefined;
  const latestAnswer = turns.findLast(turn => turn.response);
  const newChatAudit = draftAuditId ?? (showcase || handoff ? currentSessionId : null);
  const amount = budgetHint(draft);
  const attachedAudit = active ? selectedChat?.audit_session_id ?? null : newChatAudit;
  const limitedDocs = options.documents===false;
  const mismatch = allowOld!==currentSessionId && !!currentSessionId && !!active && currentSessionId !== attachedAudit;
  const useRegistryModel = Boolean(attachedAudit && status?.registry_model_access && status?.registry_model_available);
  const transfer = transferTurn?.base_audit_id === attachedAudit && turns.some(turn=>turn.id===transferTurn.id) ? transferTurn.condition_suggestions : null;
  const hasSide = Boolean(active || selectedRevision || register.audit_id);
  const showResults = hasSide && resultsOpen;
  const storageKey = `alrosa-conversation:${owner}`;

  function toggleResults(open) {
    setResultsOpen(open);
    requestAnimationFrame(() => (open ? resultsPanel : resultsToggle).current?.focus({preventScroll:true}));
  }

  function returnToComposer() {
    setResultsOpen(false);
    requestAnimationFrame(() => composer.current?.focus({preventScroll:true}));
  }

  const loadRegister = async id => { const data = await request(`/conversations/${id}/inventory`); if(activeRef.current === id) setRegister(data); };
  const open = async id => {
    setError(''); setLoading(true); activeRef.current = id;
    try {
      const data = await request(`/conversations/${id}`);
      if (activeRef.current !== id) return;
      if (id !== active) setDocuments([]);
      setAllowOld(false); setActive(id); setTurns(data.turns); setAnimatedAnswer(null);
      void loadRegister(id).catch(failure => setError(failure.message));
      setChats(old => old.map(chat => chat.id === id ? data.conversation : chat));
      sessionStorage.setItem(storageKey, id); setRevision(''); setInlineRevision(undefined); setMaterialsOpen(false);
    } catch (failure) { if(activeRef.current === id) setError(failure.message); }
    finally { if(activeRef.current === id) setLoading(false); }
  };

  useEffect(() => {
    let live = true;
    Promise.all([request('/status'), request('/conversations')]).then(([connection, list]) => {
      if (!live) return;
      setStatus(connection); setChats(list);
      const saved = sessionStorage.getItem(storageKey);
      if (!handoff?.shared && saved && list.some(chat => chat.id === saved)) void open(saved);
      else setLoading(false);
    }).catch(failure => { if (live) { setError(failure.message); setLoading(false); } });
    return () => { live = false; abort.current?.abort(); };
  }, [owner]);

  useEffect(() => {
    if (active) return;
    if (!newChatAudit) {setRegister({audit_id:null,rows:[]});return;}
    const controller = new AbortController();
    apiFetch(`/api/v1/audit/history/${newChatAudit}`,{signal:controller.signal}).then(async response=>{
      if(!response.ok)throw new Error('Не удалось открыть выбранную проверку');
      const audit=await response.json();
      if(!controller.signal.aborted)setRegister({audit_id:audit.id,rows:audit.workstations.map(row=>({...row,workstation_id:row.workstation_ext_id,installed_software:row.installed_software || []}))});
    }).catch(failure=>{if(!controller.signal.aborted)setError(failure.message);});
    return ()=>controller.abort();
  }, [active, newChatAudit]);

  const connectAudit = async (auditId, existingChatId = active) => {
    setError(''); setAttaching(true);
    try {
      if (existingChatId) {
        await request(`/conversations/${existingChatId}/audit`, {method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_base_audit_id:auditId})});
        await open(existingChatId);
      } else {setRegister({audit_id:null,rows:[]});setDraftAuditId(auditId);}
      setAuditToAttach('');
    } catch(failure) {setError(failure.message);}
    finally {setAttaching(false);}
  };

  const handleUpload = async file => {
    if (!file || busy || uploading || attaching || !canEdit) return;
    if (!/\.(csv|xlsx)$/i.test(file.name)) { setError('Выберите один реестр в формате CSV или XLSX.'); return; }
    const auditId = await onUpload(file);
    if (!auditId) return;
    setSideView('inventory');
    await connectAudit(auditId);
  };
  function stageFiles(files) {
    const issue = checkDocuments(files, documents);
    setError(issue);
    if (issue) return;
    setDocuments(old => [...old, ...files.map(file => ({name:file.name, file}))]);
    returnToComposer();
  }

  const allowDrop = useEffectEvent(() => !busy && !loading && !uploading && !attaching && !materialsOpen);
  const dropFiles = useEffectEvent(files => {
    if (files.length === 1 && /\.(csv|xlsx)$/i.test(files[0].name)) {
      if (!canEdit) { setError('Нет прав на загрузку реестра.'); return; }
      void handleUpload(files[0]);
    } else stageFiles(files);
  });
  useEffect(() => registerFileDrop(workspace.current, {
    onActive: setDragging,
    isAvailable: () => allowDrop(),
    onFiles: files => dropFiles(files),
  }), []);
  const applied = async id => { await onAuditChanged(id); await open(active); setSideView('inventory'); };

  useEffect(() => {
    const answer = bottom.current?.parentElement?.querySelector('.clarification-entry')?.closest('.assistant-message');
    (answer || bottom.current)?.scrollIntoView({ behavior: 'instant', block: answer ? 'start' : 'end' });
  }, [turns, busy]);

  useEffect(()=>{
    if (feedback.draft && !scrolled) bottom.current?.scrollIntoView({block:'end'});
  },[feedback.draft,scrolled]);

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
    if (busy || attaching) return;
    activeRef.current = null; setActive(null); setTurns([]); setError('');
    setRevision(''); setInlineRevision(undefined); setMaterialsOpen(false); setSideView('inventory'); setResultsOpen(false); setAnimatedAnswer(null); sessionStorage.removeItem(storageKey);
    setDocuments([]); setDraftAuditId(null); setAuditToAttach(''); composer.current?.focus();
  };

  const send = async (text, cloudTask = null, departmentMove = null, clarification = null, attachments = []) => {
    if (attachments.length && limitedDocs) {setError('Разрешите поиск по документам в настройках контекста или открепите файлы.');return;}
    if (mismatch || !text.trim() || busy || uploading || attaching || loading || !status?.configured || (showcase && !active && !newChatAudit)) return;
    setBusy(true); setError(''); if (!cloudTask) setDraft('');
    const controller = new AbortController(); abort.current = controller;
    let chatId = active;
    try {
      if (!chatId) {
        const chat = await request('/conversations', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ title: text.trim().slice(0, 80), audit_session_id: newChatAudit }), signal: controller.signal });
        chatId = chat.id; activeRef.current = chatId;
        setActive(chatId); setChats(old => [chat, ...old]); sessionStorage.setItem(storageKey, chatId);
        try {await loadRegister(chatId);} catch(failure) {setError(failure.message);}
      }
      const materialIds = new Set();
      for (const [i, entry] of attachments.entries()) {
        if (entry.id) { materialIds.add(entry.id); continue; }
        setProgress(`Загрузка ${i+1} из ${attachments.length} · ${entry.name}`);
        const body = new FormData();
        body.set('file', entry.file);
        const row = await request(`/conversations/${chatId}/materials`, {method:'POST', body, signal:controller.signal});
        materialIds.add(row.id);
        setDocuments(old => old.some(f => f.id === row.id) ? old.filter(f => f !== entry) : old.map(f => f === entry ? row : f));
        setMaterialsRevision(n => n+1);
      }
      setProgress('');
      const requestId = randomId();
      const pending = { id: requestId, request_id: requestId, prompt: text, status: 'pending' };
      setTurns(old => [...old, pending]);
      const registryModel = useRegistryModel && !cloudTask && !departmentMove;
      const url = `/conversations/${chatId}/turns`;
      const config = {method:'POST', headers:{'Content-Type':'application/json'}, signal:controller.signal,
        body:JSON.stringify({request_id:requestId, context:options, material_ids:materialIds.size?[...materialIds]:undefined,
          message:text,cloud_task:cloudTask,department_move:departmentMove,clarification,registry_model:registryModel})};
      if(registryModel)setLastContext({audit:attachedAudit,options,files:materialIds.size});
      const result = registryModel ? await streamAnswer(url,config,event=>setFeedback(event)) : await request(url,config);
      if (activeRef.current !== chatId) return;
      if (attachments.length && result.status !== 'failed') setDocuments([]);
      if (attachments.length && result.status === 'failed') setDraft(text);
      if (result.response?.message) setAnimatedAnswer(result.id);
      setTurns(old => old.map(turn => turn.id === requestId ? result : turn));
      if (result.status === 'failed') setError('Модель не смогла завершить ответ. Сообщение сохранено; можно повторить запрос.');
      if (result.response?.diagram) { setRevision(result.id); setInlineRevision(undefined); if (sideView!=='materials' && !selectedRevision) setSideView('plan'); }
      return result.status === 'succeeded';
    } catch (failure) {
      if (failure.name === 'AbortError') setError('Ожидание остановлено. Запрос может ещё завершаться на сервере — обновите диалог.');
      else { setError(failure.message); if (!cloudTask) setDraft(text); }
      if (chatId) {
        try { const data = await request(`/conversations/${chatId}`); if (activeRef.current === chatId) setTurns(data.turns); } catch { /* Keep locally visible input. */ }
      }
    } finally { setFeedback({}); setProgress(''); setBusy(false); abort.current = null; }
  };

  const download = async (turn = selectedRevision, workstation) => {
    try {
      const query = new URLSearchParams({download:'true'});
      if (workstation) query.set('workstation', workstation);
      const response = await apiFetch(`/api/v1/assistant/conversations/${active}/diagram/${turn.id}?${query}`);
      if (!response.ok) throw new Error('Не удалось скачать схему. Попробуйте ещё раз');
      const url = URL.createObjectURL(await response.blob()); const link = document.createElement('a');
      link.href = url; link.download = `migration-v${diagramVersions.get(turn.id)}.drawio`; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (failure) { setError(failure.message); }
  };

  function openDiagramInChat(id) {
    setInlineRevision(id);
    requestAnimationFrame(() => {
      document.getElementById(`chat-diagram-toggle-${id}`)?.focus({preventScroll:true});
      document.getElementById(`chat-diagram-${id}`)?.scrollIntoView({block:'start'});
    });
  }

  function searchMaterials(query) {
    setMaterialsOpen(false);
    returnToComposer();
    void send(`По материалам: ${query}`);
  }

  function useCurrent(){
    fresh();
    setDraftAuditId(currentSessionId);
    setAllowOld(false);
  }

  return <div ref={workspace} className={`assistant-workspace${showResults ? ' results-open' : ''}`}>
    {dragging && <div className="register-drop-hint" role="status">{!busy && !uploading && !attaching && !loading ? 'Отпустите документы или один реестр CSV/XLSX' : 'Загрузка сейчас недоступна'}</div>}
    <div className="dialogue-column">
      <div className="dialogue-toolbar">
        <label className="sr-only" htmlFor="conversation">Сохранённый диалог</label>
        <select id="conversation" value={active || ''} onChange={e => e.target.value ? open(e.target.value) : fresh()} disabled={busy || uploading || attaching}>
          <option value="">Новый план перехода</option>{chats.map(chat => <option key={chat.id} value={chat.id}>{chat.title}</option>)}
        </select>
        <button className="icon-button" aria-label="Новый диалог" title="Новый диалог" onClick={fresh} disabled={busy || uploading || attaching}><Icon name="plus"/></button>
        <button type="button" className="connection-state ghost-btn" onClick={onPrivacySettings}>
          {status ? (status.privacy_mode ? 'Конфиденциальность включена' : useRegistryModel ? 'Модель подключена'
            : status.registry_model_available ? 'Доступ модели к реестру закрыт' : status.mode === 'local_model'
              ? 'Модель внутри контура' : 'Офлайн-режим') : 'Настройки модели'}
        </button>
        {hasSide && <button ref={resultsToggle} type="button" className="ghost-btn results-toggle" aria-controls="assistant-results"
          aria-expanded={showResults} aria-label={showResults ? 'Свернуть результаты' : 'Результаты'}
          title={showResults ? 'Свернуть результаты' : 'Результаты'} onClick={() => toggleResults(!showResults)}>
          <Icon name="panelRight"/><span>Результаты</span>
        </button>}
      </div>
      <div className="chat-context">
        <button type="button" className="text-button" disabled={busy||attaching||loading} onClick={()=>setShowChats(true)}>Диалоги</button>
        <span>{attachedAudit?'Проверка №'+attachedAudit:'Без реестра'}</span>
        <button type="button" className="text-button chat-privacy" onClick={onPrivacySettings}>{status?.privacy_mode?'Конфиденциально':useRegistryModel&&status?.registry_model_external?'Внешняя модель':'Режим данных'}</button>
      </div>
      {showChats&&<Chats owner={owner} chats={chats} active={active} close={()=>setShowChats(false)} open={open}
        renamed={row=>setChats(old=>old.map(c=>c.id===row.id?row:c))}/>}
      {mismatch&&<div className="chat-conflict" role="status">
        В обзоре проверка №{currentSessionId}. В диалоге {attachedAudit?'№'+attachedAudit:'нет реестра'}.
        <div className="planning-tools"><button disabled={busy||attaching||loading} className="text-button" onClick={useCurrent}>Новый чат по №{currentSessionId}</button>
        <button className="text-button" onClick={()=>{setAllowOld(currentSessionId);if(handoff?.prompt===draft)setDraft('');}}>Продолжить прежний</button></div></div>}
      {handoff?.shared&&!active&&<p>Общая проверка доступна только для просмотра. Реестр к чату не подключён.</p>}
      <div className="dialogue-stream" aria-busy={loading} onScroll={e=>{const el=e.currentTarget;setScrolled(el.scrollHeight-el.scrollTop-el.clientHeight>160);}}>
        {loading ? <div className="chat-skeleton" role="status" aria-label="Загружаем диалоги"><span/><span/><span/></div> : !turns.length && <div className="assistant-empty">
          <div className="assistant-sign"><Icon name="chat"/></div>
          <h2>С чего начнём переход?</h2>
          <p>Расскажите о подразделении и программах. Вместе уточним условия, разберём ограничения и построим схему перехода.</p>
          <div className="suggestion-list">{suggestions.map(([title, prompt]) => <button key={title} onClick={() => { setDraft(prompt); composer.current?.focus(); }}><span>{title}</span><Icon name="arrow"/></button>)}</div>
          <p className="start-note">{attachedAudit?'Реестр подключён. Выберите задачу или напишите свой вопрос.':'Реестр и документы можно добавить через скрепку.'}</p>
        </div>}
        {turns.map(turn => <div className="dialogue-turn" key={turn.id}>
          <div className="user-message"><span className="sr-only">Вы:</span>{turn.prompt}</div>
          {turn.response && <article className="assistant-message">
            <div className="message-author"><span className="answer-mark"><Icon name="chat"/></span>Ассистент миграции</div>
            <div className={animatedAnswer === turn.id ? 'answer-prose answer-reveal' : 'answer-prose'}>
              <AnswerText message={turn.response.message}/>
            </div>
            {turn.response.diagram && <section className="chat-diagram-card" id={`chat-diagram-${turn.id}`} aria-label={`Схема миграции, версия ${diagramVersions.get(turn.id)}`}>
              <div className="chat-diagram-header">
                <div><span className="chat-diagram-version">Версия {diagramVersions.get(turn.id)}</span><h3>{turn.response.diagram.title}</h3></div>
                <button type="button" className="ghost-btn" id={`chat-diagram-toggle-${turn.id}`} aria-expanded={expandedDiagram === turn.id}
                  aria-controls={`chat-diagram-view-${turn.id}`} onClick={() => setInlineRevision(expandedDiagram === turn.id ? null : turn.id)}>
                  {expandedDiagram === turn.id ? 'Свернуть схему' : 'Показать схему'}
                </button>
              </div>
              <div id={`chat-diagram-view-${turn.id}`} hidden={expandedDiagram !== turn.id}>
                {expandedDiagram === turn.id && <DiagramViewer auth={diagramAuth} chatId={active} revisionId={turn.id} onExpired={() => location.reload()}/>}
              </div>
              <div className="chat-diagram-actions">
                <button type="button" className="ghost-btn" onClick={() => void download(turn)}>Скачать draw.io</button>
                <button type="button" className="ghost-btn" onClick={() => {setRevision(turn.id); setMapSelection(null); setSideView('plan'); setPlanView('map'); toggleResults(true);}}>Открыть в результатах</button>
                {diagrams.length > 1 && <label className="revision-select">Версии в диалоге
                  <select value={turn.id} onChange={event => openDiagramInChat(event.target.value)}>
                    {diagrams.map(item => <option key={item.id} value={item.id}>Версия {diagramVersions.get(item.id)} · {item.response.diagram.title}</option>)}
                  </select>
                </label>}
              </div>
            </section>}
            {turn.response.plan_proposal&&turn.response.facts?.length>0&&<div className="answer-actions">
              <h3>Данные для решения</h3>{turn.response.facts.map((fact,i)=><p key={i}>{fact}</p>)}
            </div>}
            {turn.response.actions.length > 0 && <div className="answer-actions"><h3>Следующие действия</h3><ul>{turn.response.actions.map((action, index) => <li key={index}>{action}</li>)}</ul></div>}
            {turn.response.unknowns.length > 0 && <details className="unknown-details"><summary>Что ещё нужно выяснить · {turn.response.unknowns.length}</summary><ul>{turn.response.unknowns.map((text, index) => <li key={index}>{text}</li>)}</ul></details>}
            {(turn.response.changes?.length > 0 || turn.response.additions?.length > 0 || turn.response.blocker_proposal) && <ChangeProposal chatId={active} turn={turn} canEdit={canEdit || showcase} onApplied={applied}/>}
            {turn.response.questions.length > 0 && latestAnswer?.id === turn.id && <section className="clarification-entry" aria-labelledby={`questions-${turn.id}`}><h3 id={`questions-${turn.id}`}>Уточним условия перехода</h3><Questions key={turn.id} questions={turn.response.questions} owner={owner} chat={active} revision={turn.id} onSend={(text,form)=>send(text,null,null,form)} busy={busy}/></section>}
            {turn.response.plan_proposal && <PlanProposal chatId={active} turnId={turn.id} canEdit={canEdit}
              onSaved={() => { setPlanRefresh(n => n + 1); setSideView('plan'); setPlanView('steps'); }}/>}
            {turn.condition_suggestions && turn.base_audit_id===attachedAudit && <button className="ghost-btn" type="button" onClick={()=>{setTransferTurn(turn);setSideView('plan');setPlanView('steps');toggleResults(true);}}>Перенести уточнения в план</button>}
            <TurnSources chatId={active} turn={turn}/>
            <div className="answer-tools"><CopyAnswer text={turn.response.message}/>
              <button className="text-button" disabled={busy} onClick={()=>{setDraft(turn.prompt);returnToComposer();}}>Изменить вопрос</button>
              <button className="text-button" disabled={busy||mismatch||!!draft.trim()||!!documents.length} onClick={()=>send(turn.prompt)}>Спросить снова</button>
            </div>
          </article>}
          {turn.status === 'failed' && <div className="turn-error"><span>Ответ не завершён. Сообщение сохранено.</span>
            {!status?.privacy_mode&&<button type="button" onClick={onPrivacySettings}>Настроить работу без модели</button>}<button onClick={() => send(turn.prompt, null, null, null, draft === turn.prompt ? documents : [])} disabled={busy}>Повторить запрос</button></div>}
        </div>)}
        {busy&&feedback.draft&&<p className="provisional"><strong>Черновик ответа</strong>{feedback.draft}</p>}
        {(busy || turns.some(turn => turn.status === 'pending')) && <p className="answer-progress" role="status"><span className="answer-dots" aria-hidden="true"><i/><i/><i/></span>{feedback.stage || (feedback.draft?'Проверяю ответ':'Готовим ответ')}…</p>}
        {scrolled&&<button className="jump-end ghost-btn" onClick={()=>bottom.current?.scrollIntoView({block:'end',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'})}>К последнему ответу</button>}
        <div ref={bottom}/>
      </div>
      <div className="composer-area">
        {status?.budget_low&&useRegistryModel&&<p role="status">Осталось не более 20% общего бюджета модели. Анализ без модели доступен в настройках.</p>}
        {error && <div role="alert" className="inline-error"><p>{error}</p>{active && <button onClick={() => open(active)} disabled={busy}>Обновить диалог</button>}</div>}
        {useRegistryModel && status.registry_model_external && <p className="context-note model-disclosure">
          <span className="model-disclosure-full">Запрос и необходимые сведения из учебного реестра передаются внешней модели.</span>
          <span className="model-disclosure-short">Запрос и данные проверки передаются внешней модели.</span>
        </p>}
        {!useRegistryModel && status?.mode === 'offline' && <p className="context-note model-disclosure">
          {status.privacy_mode?'Внешняя модель отключена. Поиск по смыслу работает на сервере проекта.':status.registry_model_available ? 'Чтобы задать вопрос модели, разрешите анализ реестра в настройках.' : 'Сейчас доступны поиск по материалам и команды для правок реестра.'}
        </p>}
        {status?.cloud_available && <div className="cloud-action"><button type="button" className="ghost-btn" disabled={busy || uploading} onClick={() => void send('Запросить общие рекомендации по переходу', 'plan')}>Запросить общие рекомендации</button><p className="context-note">Учебный режим. Провайдер получает тип общей задачи. Запрос не использует реестр, переписку или файлы.</p></div>}
        {materialsOpen && <AttachmentDialog privateMode={status?.privacy_mode} chatId={active} files={documents} onSelect={setDocuments}
          onFiles={stageFiles} onClose={() => setMaterialsOpen(false)} audit={attachedAudit}>
          <div className="audit-attachment">
          {auditSessions.length>0&&<details className="audit-picker">
            <summary>{attachedAudit?'Сменить проверку':'Выбрать проверку'}</summary>
            <form onSubmit={event=>{event.preventDefault();const picker=event.currentTarget.closest('details');if(!auditToAttach||busy||uploading||attaching)return;picker.open=false;setMaterialsOpen(false);void connectAudit(Number(auditToAttach));}}>
              <label>Сохранённая проверка <select aria-label="Сохранённая проверка" value={auditToAttach} onChange={event=>setAuditToAttach(event.target.value)}>
                <option value="">Выберите реестр</option>{auditSessions.map(audit=><option key={audit.id} value={audit.id} disabled={audit.id===attachedAudit}>№{audit.id} · {audit.filename}{audit.id===currentSessionId?' · выбран в обзоре':''}</option>)}
              </select></label>
              <button className="ghost-btn" disabled={!auditToAttach||busy||uploading||attaching}>Подключить проверку</button>
              {active&&attachedAudit&&<small>Новые ответы будут использовать выбранный реестр.</small>}
            </form>
          </details>}
          {canEdit && <label className="attachment-upload">{uploading ? 'Загружаем…' : 'Загрузить реестр'}<input type="file" accept=".csv,.xlsx" aria-label="Прикрепить реестр CSV или XLSX" onChange={event => {const file = event.target.files[0]; event.target.value = ''; setMaterialsOpen(false); void handleUpload(file);}} disabled={busy || uploading || attaching}/></label>}
          {canEdit && <a href="/templates/workstations.csv" download>Шаблон реестра CSV</a>}
          </div>
          <details className="context-options"><summary>Что доступно ассистенту</summary>
            <p>При подключённой модели отправляются ваш вопрос и сводка проверки. Отключённые категории не добавляются отдельно. Сведения могут повторяться в переписке или самом вопросе.</p>
            {Object.entries({history:'История диалога и условия',documents:'Фрагменты документов',rows:'Строки рабочих мест',rules:'Правила ПО и причины ограничений'}).map(([key,label])=>
              <label key={key}><input type="checkbox" checked={options[key]!==false} onChange={e=>{
                const value={...options,[key]:e.target.checked};setOptions(value);
                try{sessionStorage.setItem('context:'+owner,JSON.stringify(value));}catch{setError('Настройки действуют до закрытия чата.');}
              }}/>{label}</label>)}
            {lastContext&&<p>Настройки последнего запроса к модели в открытом окне · №{lastContext.audit}. Разрешены {['сводка',
              lastContext.options.rows!==false&&'строки ПК',lastContext.options.rules!==false&&'правила',
              lastContext.options.history!==false&&'история',lastContext.options.documents!==false&&(lastContext.files?'файлы ('+lastContext.files+')':'поиск в базе')].filter(Boolean).join(', ')}.</p>}
            <p>Выбор действует в этой вкладке. Полностью отключить модели можно в настройках конфиденциальности.</p>
          </details>
        </AttachmentDialog>}
        {onBudget && amount!==null && attachedAudit===currentSessionId && !handoff && !documents.length &&
          <button type="button" disabled={busy||loading} className="text-button" onClick={()=>onBudget(amount)}>
            Рассчитать модернизацию на {amount.toLocaleString('ru-RU')} ₽
          </button>}
        <form className="message-composer" onSubmit={e => { e.preventDefault(); void send(draft, null, null, null, documents); }}>
          <AttachmentTray files={documents} busy={busy} progress={progress} remove={entry => setDocuments(old => old.filter(row => row !== entry))}/>
          <button type="button" className="attach-trigger" aria-label="Прикрепить файл или выбрать реестр" title="Файлы чата и реестр"
            aria-haspopup="dialog" disabled={busy || loading || attaching || uploading} onClick={() => setMaterialsOpen(true)}>
            <Icon name="paperclip"/>
          </button>
          <label className="sr-only" htmlFor="migration-message">Сообщение ассистенту</label>
          <textarea ref={composer} id="migration-message" rows={1} placeholder="Напишите сообщение…" value={draft} onChange={e => setDraft(e.target.value)} maxLength={6000} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(draft, null, null, null, documents); } }}/>
          <button className={busy ? 'send-button is-stop' : 'send-button'} type={busy ? 'button' : 'submit'}
            aria-label={busy ? 'Остановить ожидание' : 'Отправить сообщение'} title={busy ? 'Остановить ожидание' : 'Отправить сообщение'}
            disabled={!busy && (mismatch || !draft.trim() || !status?.configured || uploading || attaching || loading || (showcase && !active && !newChatAudit))}
            onClick={busy ? () => abort.current?.abort() : undefined}><Icon name={busy ? 'stop' : 'send'}/></button>
        </form>
        <p className="assistant-footnote">Enter — отправить, Shift + Enter — новая строка. Правки нужно подтвердить.</p>
      </div>
    </div>
    {hasSide && <aside id="assistant-results" className="diagram-column" aria-label="Результаты" hidden={!showResults}>
      <div className="results-header"><h2>Результаты</h2><button ref={resultsPanel} type="button" className="icon-button" aria-label="Закрыть результаты" onClick={() => toggleResults(false)}><Icon name="close"/></button></div>
      <div className="result-tabs" role="group" aria-label="Разделы результатов"><button aria-pressed={sideView === 'plan'} disabled={!active} onClick={() => setSideView('plan')}>План</button><button aria-pressed={sideView === 'inventory'} onClick={() => setSideView('inventory')}>Реестр · {register.rows.length}</button><button aria-pressed={sideView === 'materials'} disabled={!active} onClick={() => setSideView('materials')}>Материалы</button></div>
      {active && sideView === 'plan' && <div className="plan-view-switch" role="group" aria-label="Режим просмотра плана"><button className="ghost-btn" aria-pressed={planView==='steps'} onClick={()=>setPlanView('steps')}>Шаги и условия</button><button className="ghost-btn" aria-pressed={planView==='map'} disabled={!selectedRevision} onClick={()=>setPlanView('map')}>Схема и цифры</button></div>}
      {active && <div hidden={sideView !== 'plan' || planView !== 'steps'}><ConditionsPanel key={`${active}:${attachedAudit ?? ''}:${planRefresh}`} owner={owner} chatId={active} auditId={attachedAudit} suggestedSteps={selectedRevision?.response.actions || []} suggestions={transfer} onDismissSuggestions={()=>setTransferTurn(null)}/></div>}
      {active && sideView==='materials' && <MaterialsPanel key={`${active}:${materialsRevision}`} chatId={active} busy={busy}
        onSearch={searchMaterials} onUploaded={() => setMaterialsOpen(false)}/>}
      {sideView === 'inventory' && <InventoryPanel key={register.audit_id || 'empty'} rows={register.rows} auditId={register.audit_id} canEdit={canEdit} canMove={Boolean(active && register.audit_id && !busy)} onMove={move=>{returnToComposer();return send('Предпросмотр изменения подразделения',null,move);}} onPrompt={text => {setDraft(text);returnToComposer();}}/>}
      {sideView === 'plan' && planView==='map' && selectedRevision && <>
        <div className="diagram-heading"><div><h2>Схема миграции</h2><p>Откройте граф решений или разберите рабочее место. Список мест доступен в ветках листа «Карта миграции».</p></div><button className="ghost-btn" onClick={() => void download(selectedRevision, mapWorkstation)}>Скачать draw.io</button></div>
        <label className="revision-select">Версия схемы<select value={selectedRevision.id} onChange={e => {setMapSelection(null); setRevision(e.target.value);}}>{diagrams.map((turn, index) => <option key={turn.id} value={turn.id}>Версия {index + 1} · {turn.response.diagram.title}</option>)}</select></label>
        {mapWorkstation && <button type="button" className="ghost-btn" onClick={() => setMapSelection(null)}>Сбросить выбор рабочего места</button>}
        <DiagramViewer key={selectedRevision.id} auth={diagramAuth} chatId={active} revisionId={selectedRevision.id} workstation={mapWorkstation} onExpired={() => location.reload()}
          renderEvidence={selectedRevision.base_audit_id ? status => <MapEvidence key={status} chatId={active} turnId={selectedRevision.id} status={status}
            activeAudit={selectedRevision.base_audit_id === attachedAudit} canEdit={canEdit && !busy}
            onShowWorkstation={workstation => setMapSelection({turnId: selectedRevision.id, workstation})}
            onDraft={async message => {
              if (document.fullscreenElement) await document.exitFullscreen().catch(() => {});
              setDraft(message);
              returnToComposer();
            }} /> : undefined}/>
      </>}
    </aside>}
  </div>;
}
