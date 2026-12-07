import { useMemo } from 'react';
import Icon from './Icon';
import Mosaic from './Mosaic';

export default function Overview({ rows, blockers, onDepartment, onReport, onCriteria, onUpload, canEdit, loading, scanKey, onPick }) {
  const departments = useMemo(() => {
    const map = new Map();
    rows.forEach(row => {
      const group = map.get(row.department) || { name: row.department, total: 0, ready: 0, prepare: 0, blocked: 0 };
      group.total++; group[row.status === 'Готов' ? 'ready' : row.status === 'Частично' ? 'prepare' : 'blocked']++;
      map.set(row.department, group);
    });
    return [...map.values()].sort((a, b) => b.blocked - a.blocked || a.name.localeCompare(b.name));
  }, [rows]);
  if (loading) return <div className="overview-skeleton" role="status" aria-label="Загружаем реестр" aria-busy="true"><div/><div/><div/><div/></div>;
  if (!rows.length) return <section className="empty-register"><Icon name="workstations"/><h2>Для анализа нужен реестр</h2><p>Загрузите CSV или XLSX с оборудованием и программами. Система проверит рабочие места по правилам их подразделений.</p>{canEdit && <label className="upload-action">Загрузить реестр<input type="file" accept=".csv,.xlsx" aria-label="Выбрать реестр для анализа" onChange={onUpload}/></label>}<button className="text-button" onClick={onCriteria}>Сначала проверить правила групп<Icon name="arrow"/></button></section>;
  const metrics = [['В реестре', rows.length], ['Соответствуют правилам', rows.filter(r => r.status === 'Готов').length], ['Требуют подготовки', rows.filter(r => r.status === 'Частично').length], ['С ограничениями', rows.filter(r => r.status === 'Не готов').length]];
  return <div className="overview-workspace">
    <div className="overview-intro"><div><h2>Подготовка подразделений</h2><p>Найдите ограничения, проверьте причины и определите следующую очередь перехода.</p></div><button className="ghost-btn" onClick={onReport}>Открыть отчёт<Icon name="arrow"/></button></div>
    <dl className="summary-strip">{metrics.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{new Intl.NumberFormat('ru').format(value)}</dd></div>)}</dl>
    <div className="preview-context"><span>Текущий предпросмотр</span><p>По действующим правилам групп. Сохранённый результат аудита может отличаться.</p></div>
    <div className="overview-columns">
      <section className="department-section"><h3>Подразделения</h3><div className="department-table"><div className="department-table-head"><span>Подразделение</span><span>Соответствуют</span><span>Подготовка / ограничения</span></div>
        {departments.map(group => <button className="department-row" key={group.name} onClick={() => onDepartment(group.name)}><span className="department-name">{group.name}<small>{group.total} рабочих мест</small></span><span className="department-ready">{group.ready}<small>из {group.total}</small><span className="readiness-track" aria-hidden="true"><i style={{width:`${group.ready / group.total * 100}%`}}/></span></span><span className="department-issues"><span>{group.prepare} / {group.blocked}</span><Icon name="arrow"/></span></button>)}
      </div></section>
      <section className="obstacles-section"><h3>Что требует внимания</h3><p className="muted">Одинаковые причины сгруппированы по типу.</p><div className="obstacle-list">{blockers.length ? blockers.map(([type, value]) => <div className="obstacle-row" key={type}><div><strong>{type}</strong><p>{value.fix}</p></div><span>{value.count}<small>причин</small></span></div>) : <p className="empty">По текущим правилам причин не найдено. Проверьте полноту сведений о программах и оборудовании.</p>}</div><button className="text-button" onClick={onCriteria}>Проверить критерии групп<Icon name="arrow"/></button></section>
    </div>
    <details className="fleet-map"><summary>Карта рабочих мест<span>{rows.length} мест</span></summary><Mosaic rows={rows} scanKey={scanKey} focus={null} onPick={onPick}/></details>
  </div>;
}
