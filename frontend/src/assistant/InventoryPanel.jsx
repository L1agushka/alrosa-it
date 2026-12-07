import { useMemo, useState } from 'react';

export default function InventoryPanel({ rows, auditId, onPrompt }) {
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(0);
  const filtered = useMemo(() => rows.filter(row => `${row.workstation_id} ${row.user_fullname || ''} ${row.department}`.toLocaleLowerCase('ru').includes(query.toLocaleLowerCase('ru'))), [rows, query]);
  const visible = filtered.slice(page * 25, (page + 1) * 25);
  return <section className="inventory-panel" aria-label="Таблица сотрудников и рабочих мест">
    <h2>Реестр рабочих мест</h2><p className="muted">{auditId ? `Аудит №${auditId} · ` : ''}{rows.length} строк. Правки из промпта сначала показываются для проверки.</p>
    <label className="sr-only" htmlFor="inventory-search">Найти сотрудника или рабочее место</label><input id="inventory-search" className="search" placeholder="Сотрудник, номер или подразделение…" value={query} onChange={e => { setQuery(e.target.value); setPage(0); }}/>
    <div className="inventory-table"><table><thead><tr><th>Рабочее место / сотрудник</th><th>Подразделение</th><th>ОЗУ</th></tr></thead><tbody>{visible.map(row => <tr key={row.workstation_id}><td><strong>{row.workstation_id}</strong><span>{row.user_fullname || 'Не указан'}</span><details><summary>Конфигурация</summary><p>{row.cpu_cores} ядер · {row.disk_gb} ГБ · {row.current_os || 'ОС не указана'}</p><p>{row.installed_software.join(', ') || 'Нет сведений о ПО'}</p></details></td><td>{row.department}</td><td>{row.ram_gb} ГБ</td></tr>)}</tbody></table>{!visible.length && <p className="empty">Совпадений нет. Попробуйте другой запрос.</p>}</div>
    <div className="inventory-pagination"><button disabled={!page} onClick={() => setPage(value => value - 1)}>Назад</button><span>{filtered.length ? `${page * 25 + 1}–${Math.min((page + 1) * 25, filtered.length)} из ${filtered.length}` : '0 строк'}</span><button disabled={(page + 1) * 25 >= filtered.length} onClick={() => setPage(value => value + 1)}>Далее</button></div>
    <button className="text-button" onClick={() => onPrompt('Установи ОЗУ 16 ГБ для подразделения "НАЗВАНИЕ"')}>Изменить данные через ассистента</button>
    <p className="context-note">Таблица содержит сотрудников и их АРМ. Учётные записи для входа в сервис здесь не редактируются.</p>
  </section>;
}
