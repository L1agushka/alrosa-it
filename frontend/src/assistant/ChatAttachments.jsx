import { useEffect, useRef, useState } from 'react';
import Icon from '../Icon';
import { request } from './client';

import { checkDocuments, documentTypes } from './documents.mjs';

// Adapted from Sinoniks ChatAttachments. Keep local files local until the user sends.
export function AttachmentTray({ files, remove, busy, progress }) {
  if (!files.length) return null;
  return <div className="attachment-tray" aria-label="Файлы к вопросу">
    {files.map(item => <button type="button" key={item.id || item.name} disabled={busy}
      aria-label={`Открепить ${item.name}`} title={`Открепить ${item.name}`} onClick={() => remove(item)}>
      <Icon name="file"/><span>{item.name}</span>{item.digest && <small>{item.digest.slice(0,6)}</small>}<Icon name="close"/>
    </button>)}
    <small role="status">{progress || 'Поиск только в выбранных файлах'}</small>
  </div>;
}

export function AttachmentDialog({ chatId, files, onSelect, onFiles, onClose, audit, children }) {
  const modal = useRef(null);
  const [search, setSearch] = useState('');
  const [library, setLibrary] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    const dialog = modal.current;
    dialog.showModal();
    const controller = new AbortController();
    request(chatId ? `/conversations/${chatId}/materials` : '/materials', {signal:controller.signal})
      .then(rows => { if (!controller.signal.aborted) setLibrary(rows); })
      .catch(err => { if (!controller.signal.aborted) setError(err.message); });
    return () => { controller.abort(); dialog.close(); };
  }, [chatId]);
  const rows = library?.filter(row => row.name.toLowerCase().includes(search.toLowerCase().trim()));
  return <dialog ref={modal} className="file-dialog" aria-labelledby="file-dialog-title"
    onCancel={onClose} onClick={e => { if(e.target === modal.current) onClose(); }}>
    <div className="file-dialog-body">
      <header><h2 id="file-dialog-title">Файлы чата</h2>
        <button type="button" className="icon-button" aria-label="Закрыть файлы" onClick={onClose}><Icon name="close"/></button>
      </header>
      <label className="file-drop-action"><Icon name="paperclip"/>Прикрепить документы
        <input type="file" multiple accept={documentTypes} aria-label="Прикрепить документы" onChange={e => {
          const next = Array.from(e.target.files);
          e.target.value = '';
          const issue = checkDocuments(next, files);
          if (issue) { setError(issue); return; }
          if (next.length) { onFiles(next); onClose(); }
        }}/>
      </label>
      <p>До 5 файлов по 900 КБ. PDF с текстом, DOCX, TXT и MD. До 128 КБ текста на файл. Документы сохраняются в чате при отправке.</p>
      <section aria-label="Реестр"><h3>{audit ? `Реестр №${audit}` : 'Реестр'}</h3>{children}</section>
      <section aria-label="База знаний">
        <h3>База знаний чата</h3>
        <p>По умолчанию поиск идёт по последним версиям. Выберите файлы, чтобы сузить поиск. В онлайн-режиме найденные фрагменты могут попасть в запрос к модели.</p>
        {error && <p role="alert">{error}</p>}
        {!library && !error && <p role="status">Загружаем список…</p>}
        {!!library?.length && <input type="search" placeholder="Поиск по названию" aria-label="Поиск по названию" value={search} onChange={e => setSearch(e.target.value)}/>}
        {rows?.length === 0 && <p>{library.length ? 'Совпадений нет' : 'Здесь появятся отправленные документы.'}</p>}
        <div className="file-library">
          {rows?.map(item => {
            const selected = files.some(f => f.id === item.id);
            return <button type="button" key={item.id} aria-pressed={selected} disabled={!selected && files.length >= 5}
              onClick={() => onSelect(selected ? files.filter(f => f.id !== item.id) : [...files, item])}>
              <Icon name={selected ? 'check' : 'file'}/><span>{item.name}</span><small>{item.digest.slice(0,8)}</small>
            </button>;
          })}
        </div>
      </section>
      <footer><button className="primary-btn" type="button" onClick={onClose}>{files.length ? `Готово · ${files.length} из 5` : 'К сообщению'}</button></footer>
    </div>
  </dialog>;
}
