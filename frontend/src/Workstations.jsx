import { useMemo, useState } from "react";

const tone = { "Готов": "ok", "Частично": "warn", "Не готов": "bad", "Нет оценки": "warn" };
const order = { "Не готов": 0, "Частично": 1, "Нет оценки": 2, "Готов": 3 };
const sorts = { id: "По номеру", status: "Сначала проблемные", issues: "По числу замечаний" };

function Card({ w, i, onPick }) {
  return (
    <button className={`wcard ${tone[w.status]}`} style={{ "--i": i }} onClick={() => onPick(w)}>
      <div className="wc-top">
        <span className="wc-id">{w.id}</span>
        <span className="wc-status"><i />{w.status}</span>
      </div>
      <div className="wc-user">{w.user && w.user!=="—" ? <><strong>{w.user}</strong><span>{w.department}</span></> : <strong>{w.department}</strong>}</div>
      <div className="wc-body">
        <span>ОЗУ <b>{w.ram} ГБ</b> · Ядра <b>{w.cores}</b></span>
        <span>ПО в реестре <b>{w.programs}</b> · Замечаний <b>{w.blockers.length}</b></span>
      </div>
      <div className="wc-foot">
        <span className="wc-wave">{w.wave === "—" ? "Без волны" : w.wave}</span>
        {[...new Set(w.blockers.map(b => b.type))].map(type => <em key={type}>{type}</em>)}
      </div>
    </button>
  );
}

export default function Workstations({ rows, onPick, onUpload, error, canEdit, uploading, initialStatus = '', initialDepartment = '', initialReason = '' }) {
  const [q, setQ] = useState("");
  const [st, setSt] = useState(initialStatus);
  const [dept, setDept] = useState(initialDepartment);
  const [reason, setReason] = useState(initialReason);
  const [sort, setSort] = useState("id");
  const [limit, setLimit] = useState(24);

  const depts = useMemo(() => [...new Set(rows.map((r) => r.department))].sort(), [rows]);
  const list = useMemo(() => {
    const t = q.toLowerCase();
    const f = rows.filter((r) => (!st || r.status === st) && (!dept || r.department === dept)
      && (!reason || r.blockers.some(issue => issue.type === 'ПО' && issue.text === reason))
      && [r.id, r.user, r.department].some((x) => x.toLowerCase().includes(t)));
    if (sort === "status") f.sort((a, b) => order[a.status] - order[b.status] || a.id.localeCompare(b.id));
    if (sort === "issues") f.sort((a, b) => b.blockers.length - a.blockers.length);
    if (sort === "id") f.sort((a, b) => a.id.localeCompare(b.id, undefined, {numeric: true}));
    return f;
  }, [rows, q, st, dept, reason, sort]);

  const reset = () => { setQ(""); setSt(""); setDept(""); setReason(""); setLimit(24); };
  const count = (s) => rows.filter((r) => r.status === s).length;
  const set = (fn) => (e) => { fn(e.target.value); setLimit(24); };

  return (
    <div className="ws">
      <div className="ws-tools">
        <input aria-label="Поиск рабочего места" className="search ws-search" value={q} onChange={set(setQ)} placeholder="Найти место, сотрудника или отдел" />
        <div className="seg">
          {[["", "Все", rows.length], ...Object.keys(tone).map((s) => [s, s, count(s)])].map(([v, l, n]) => (
            <button key={l} aria-pressed={st === v} className={st === v ? "on" : ""} onClick={() => { setSt(v); setLimit(24); }}>{l} <span>{n}</span></button>
          ))}
        </div>
        <select aria-label="Подразделение" className="search" value={dept} onChange={set(setDept)}>
          <option value="">Все отделы</option>{depts.map((d) => <option key={d}>{d}</option>)}
        </select>
        <select aria-label="Порядок рабочих мест" className="search" value={sort} onChange={(e) => setSort(e.target.value)}>
          {Object.entries(sorts).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
          {canEdit && (
              <div className="ws-files">
                  <label className="upload-action">{uploading ? "Проверяем реестр…" : "Загрузить CSV / XLSX"}<input aria-label="Выбрать реестр" type="file" accept=".csv,.xlsx" onChange={onUpload} disabled={uploading} /></label>
                  <a className="ghost-btn" href="/templates/workstations.csv" download>Шаблон реестра CSV</a>
              </div>
          )}
      </div>

      {error && <div className="error">{error}. Скачайте шаблон и сверьте названия колонок.</div>}
      {reason && <div className="preview-context"><span>{reason}</span><button type="button" className="text-button" onClick={() => { setReason(''); setLimit(24); }}>Снять фильтр по замечанию</button></div>}
      <div className="ws-count">Найдено <strong>{list.length}</strong> из {rows.length}</div>

      {list.length ? (
        <div className="ws-grid">
          {list.slice(0, limit).map((w, i) => <Card key={w.id} w={w} i={i % 24} onPick={onPick} />)}
        </div>
      ) : (
        <div className="ws-empty"><strong>{rows.length ? "Рабочие места не найдены" : "Реестр ещё не загружен"}</strong><span>{rows.length ? "Измените запрос или сбросьте фильтры." : "Скачайте шаблон, заполните его и загрузите CSV или XLSX."}</span><button className="ghost-btn" onClick={reset}>Сбросить фильтры</button></div>
      )}

      {list.length > limit && <button className="ghost-btn ws-more" onClick={() => setLimit(limit + 24)}>Показать ещё ({list.length - limit})</button>}
    </div>
  );
}
