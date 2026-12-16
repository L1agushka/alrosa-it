import { useEffect, useRef, useState } from "react";
import { recommendedAction } from "./DepartmentReport";
import {apiFetch} from "./api";
import { StatusBadge } from "./ui";

export default function WorkstationModal({ selected, onClose, onSave, onAsk, onUpgrade, audit }) {
  const dialog = useRef(null);
  const [history,setHistory]=useState(null);
  async function loadHistory(){
    try {
      const result=await apiFetch('/api/v1/audit/history/'+audit.id+'/station-history',{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({station:selected.id})});
      if(!result.ok)throw Error();
      setHistory(await result.json());
    }catch{setHistory(false);}
  }
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!selected) return;
    const previous = document.activeElement;
    dialog.current?.focus();
    const keyboard = e => {
      if (e.key === "Escape") onClose();
      if (e.key === "Tab") {
        const buttons = dialog.current?.querySelectorAll('button, [href], input, select, textarea, [tabindex="0"]');
        if (!buttons?.length) { e.preventDefault(); return; }
        const first=buttons[0], last=buttons[buttons.length-1];
        if (e.shiftKey && (document.activeElement===first || document.activeElement===dialog.current)) {e.preventDefault();last.focus();}
        else if (!e.shiftKey && document.activeElement===last) {e.preventDefault();first.focus();}
      }
    };
    document.addEventListener("keydown",keyboard);
    return () => {document.removeEventListener("keydown",keyboard); previous?.focus?.();};
  },[selected,onClose]);
  if (!selected) return null;
  const software = selected.installed || selected.installed_software || [];
  const blockers = selected.blockers || [];
  async function save(event) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setSaving(true);
    setError("");
    try {
      await onSave(selected.id, {
        department: fields.get("department").trim(),
        user_fullname: fields.get("user_fullname").trim() || null,
        current_os: fields.get("current_os").trim() || null,
        ram_gb: Number(fields.get("ram_gb")),
        cpu_cores: Number(fields.get("cpu_cores")),
        disk_gb: Number(fields.get("disk_gb")),
        installed_software: fields.get("installed_software").split(/[;\n]/).map(name=>name.trim()).filter(Boolean),
      });
    } catch (failure) {
      setError(failure.message);
    } finally {
      setSaving(false);
    }
  }
  return <div className="modal-overlay" onClick={onClose}>
    <section ref={dialog} className="modal audit-details" role="dialog" aria-modal="true" aria-labelledby="station-title" tabIndex={-1} onClick={e=>e.stopPropagation()}>
      <header className="modal-header"><div><h2 id="station-title">{selected.id}</h2><p>{selected.department} · {selected.user}</p></div><button className="ghost-btn" onClick={onClose}>Закрыть</button></header>
      <div className="modal-status"><StatusBadge status={selected.status}/><strong>{selected.wave}</strong></div>
      <p className="preview-note">Статус взят из сохранённой проверки подразделения.</p>
      <div className="details-grid">
        <div><span>Оперативная память</span><strong>{selected.ram ?? "—"} ГБ</strong></div>
        <div><span>Ядра процессора</span><strong>{selected.cores ?? "—"}</strong></div>
        <div><span>Объём диска</span><strong>{selected.disk ?? "—"} ГБ</strong></div>
        <div><span>Текущая ОС</span><strong>{selected.os || "Не указана"}</strong></div>
      </div>
      <p>Проверка №{audit?.id}{audit?.source ? ' · предыдущая №'+audit.source : ''} · {selected.targetOs || audit?.target}</p>
      {onUpgrade && <button className="ghost-btn" disabled={saving} onClick={onUpgrade}>Рассчитать модернизацию</button>}
      {onAsk && <button className="ghost-btn" disabled={saving} onClick={()=>onAsk(selected)}>Обсудить с ассистентом</button>}
      {audit?.source&&!audit.shared&&<details className="station-history" onToggle={e=>{if(e.currentTarget.open&&!history)void loadHistory();}}>
        <summary>История рабочего места</summary>
        {history===false?<p>Не удалось загрузить историю. Откройте раздел повторно.</p>:history===null?<p>Загружаем…</p>:
          history.length?history.map(row=><p key={row.id}>№{row.id} · {row.department} · {row.ram_gb} ГБ ОЗУ · {row.cpu_cores} ядер · диск {row.disk_gb} ГБ · волна {row.wave||'—'}</p>):<p>Нет доступных версий.</p>}
      </details>}
      <h3>Что мешает переходу</h3>
      {blockers.length ? <ul className="station-blockers">{blockers.map((b,i)=><li key={i}><strong>{b.type || "Ограничение"}</strong><p>{b.text || String(b)}</p><p>{recommendedAction(b)}</p></li>)}</ul> : <p className="preview-note">В сохранённой проверке замечаний нет.</p>}
      <h3>Установленные программы · {software.length}</h3>
      {software.length ? <ul className="station-software">{software.map((name,i)=><li key={i}>{name}</li>)}</ul> : <p>Список программ не передан в реестре.</p>}
      {onSave && <details className="conditions-panel workstation-edit">
        <summary>Редактировать рабочее место</summary>
        <form className="conditions-form" onSubmit={save}>
          <fieldset disabled={saving}>
            <label>Подразделение<input name="department" defaultValue={selected.department} maxLength={255} required /></label>
            <label>Сотрудник<input name="user_fullname" defaultValue={selected.user === "—" ? "" : selected.user} maxLength={255} /></label>
            <label>Текущая ОС<input name="current_os" defaultValue={selected.os} maxLength={100} /></label>
            {[[ "ram_gb", "ОЗУ, ГБ", selected.ram ], [ "cpu_cores", "Ядра процессора", selected.cores ], [ "disk_gb", "Диск, ГБ", selected.disk ]].map(([name,label,initial]) =>
              <label key={name}>{label}<input name={name} type="number" min={0} max={1048576} step={1} defaultValue={initial} required /></label>)}
            <label>Установленные программы<textarea name="installed_software" rows={3} defaultValue={software.join("\n")} /></label>
          </fieldset>
          {error && <p role="alert">{error}</p>}
          <p className="preview-note">Сохраним новую проверку с пересчитанной готовностью. Исходный снимок останется в истории.</p>
          <button className="primary-btn" disabled={saving}>{saving ? "Сохраняем…" : "Сохранить и пересчитать"}</button>
        </form>
      </details>}
    </section>
  </div>;
}
