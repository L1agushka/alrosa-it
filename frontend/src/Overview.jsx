import { useMemo } from 'react';
import { DecisionSummary } from './DecisionSummary';
import Icon from './Icon';
import Mosaic from './Mosaic';
import AuditComparison from './AuditComparison';

export default function Overview({ showcase, onPlan, onUpgrade, onAsk, rows, blockers, audit, history, rechecking, onRecheck, onSelectAudit, onDepartment, onReason, onReport, onCriteria, onUpload, canEdit, loading, scanKey, onPick }) {
  const departments = useMemo(() => {
    const map = new Map();
    rows.forEach(row => {
      const group = map.get(row.department) || { name: row.department, total: 0, ready: 0, prepare: 0, blocked: 0 };
      group.total++;
      if (row.status === 'Готов') group.ready++;
      if (row.status === 'Частично') group.prepare++;
      if (row.status === 'Не готов') group.blocked++;
      map.set(row.department, group);
    });
    return [...map.values()].sort((a, b) => b.blocked - a.blocked || a.name.localeCompare(b.name));
  }, [rows]);
  const frequentSoftware = useMemo(() => {
    const counts = new Map();
    for (const row of rows) {
      const reasons = new Set(row.blockers.filter(issue => issue.type === 'ПО').map(issue => issue.text));
      for (const reason of reasons) counts.set(reason, (counts.get(reason) || 0) + 1);
    }
    return [...counts].sort(([a, n], [b, m]) => m - n || a.localeCompare(b)).slice(0, 3);
  }, [rows]);
  if (loading) return <div className="overview-skeleton" role="status" aria-label="Загружаем реестр" aria-busy="true"><div/><div/><div/><div/></div>;
  if (!rows.length) return <section className="empty-register"><Icon name="workstations"/><h2>Для анализа нужен реестр</h2><p>Загрузите CSV или XLSX с оборудованием и программами. Система проверит рабочие места по правилам их подразделений.</p>{canEdit && <label className="upload-action">Загрузить реестр<input type="file" accept=".csv,.xlsx" aria-label="Выбрать реестр для анализа" onChange={onUpload}/></label>}<button className="text-button" onClick={onCriteria}>Сначала проверить правила групп<Icon name="arrow"/></button></section>;
  const metrics = [['В реестре', rows.length], ['Соответствуют правилам', rows.filter(r => r.status === 'Готов').length], ['Требуют подготовки', rows.filter(r => r.status === 'Частично').length], ['С ограничениями', rows.filter(r => r.status === 'Не готов').length]];
  const previous = history.find(item => item.id === audit?.source);
  const compare = previous?.summary && audit?.summary;
  const targets = [...new Set(rows.map(row => row.targetOs).filter(Boolean))];
  const targetText = targets.length > 1 ? `Целевых ОС: ${targets.length}` : targets[0] || audit?.target;
  return <div className="overview-workspace">
    <div className="overview-intro"><div><h2>К переходу готовы {metrics[1][1]} из {rows.length} ПК</h2>
      {departments[0]?.blocked>0 && <p>Больше всего блокировок в подразделении «{departments[0].name}» · {departments[0].blocked} ПК</p>}</div>
      <button className="ghost-btn" onClick={onReport}>Открыть отчёт<Icon name="arrow"/></button></div>
    <dl className="summary-strip">{metrics.map(([label,value],i)=><div key={label}><dt>{label}</dt>
      <dd><button aria-label={label+' · '+value} onClick={()=>onDepartment('', ['','Готов','Частично','Не готов'][i])}>{value}</button></dd></div>)}</dl>
    <div className="preview-context"><span>Проверка №{audit?.id} · {targetText}</span>
      {audit?.version === 1 && <p>Проверка по прежним правилам. Повторите её, чтобы учесть неизвестные программы и необходимые замены.</p>}
      {compare && <p>По сравнению с проверкой №{previous.id}: соответствуют правилам {previous.summary.ready} → {audit.summary.ready}, требуют подготовки {previous.summary.upgrade_required} → {audit.summary.upgrade_required}, с ограничениями {previous.summary.blocked} → {audit.summary.blocked}.</p>}
    </div>
    <div className="tools audit-history-controls">
      <label>История проверок <select className="search" value={audit?.id || ''} onChange={event => onSelectAudit(Number(event.target.value))}>
        {!history.some(item => item.id === audit?.id) && <option value={audit?.id || ''}>Проверка №{audit?.id}</option>}
        {history.map(item => <option key={item.id} value={item.id}>№{item.id} · {item.filename}{item.is_shared ? ' · Доступ для просмотра' : ''}</option>)}
      </select></label>
      {canEdit && !audit?.shared && <button className="ghost-btn" onClick={onRecheck} disabled={rechecking}>{rechecking ? 'Проверяем реестр…' : 'Проверить по актуальным правилам'}</button>}
    </div>
    {showcase&&<details className="restore-audit"><summary>Вернуть учебный реестр</summary>
      <p>Появится отдельная проверка с 48 исходными ПК. Ваши проверки и настройки сохранятся.</p>
      <button className="ghost-btn" disabled={rechecking} onClick={()=>onRecheck('seed')}>Создать учебную копию</button>
    </details>}
    {audit&&<DecisionSummary key={audit.id} audit={audit} rows={rows} onPlan={onPlan} onUpgrade={onUpgrade} onAsk={onAsk} onPick={onPick} editable={canEdit&&!audit.shared}/>}
    {previous && canEdit && !audit.shared && <details className="restore-audit" key={'restore-'+audit.id}>
      <summary>Восстановить реестр из проверки №{previous.id}</summary>
      <p>Создадим новую проверку с прежними строками и целевой ОС. Текущая версия сохранится. Правила и блокировки останутся действующими.</p>
      <button className="ghost-btn" disabled={rechecking} onClick={()=>onRecheck('restore')}>Восстановить и пересчитать</button>
    </details>}
    {previous && <AuditComparison key={audit.id} audit={audit} rows={rows} onPick={onPick}/>}
    <div className="overview-columns">
      <section className="department-section"><h3>Подразделения</h3><div className="dept-grid">
      <div className="dept-head"><span>Подразделение</span><span>Готовы</span><span>Подготовка</span><span>Блокировки</span></div>
      {departments.map(group=><div className="dept-line" key={group.name}>
        <button onClick={()=>onDepartment(group.name)}>{group.name} · {group.total}</button>
        {['Готов','Частично','Не готов'].map((status,i)=><button key={status} aria-label={group.name+' · '+status+' · '+[group.ready,group.prepare,group.blocked][i]}
          onClick={()=>onDepartment(group.name,status)}><span>{['Готовы','Подготовка','Блокировки'][i]}</span>{[group.ready,group.prepare,group.blocked][i]}</button>)}
      </div>)}</div></section>
      <section className="obstacles-section"><h3>Что требует внимания</h3><p className="muted">Число рабочих мест с замечаниями каждого типа.</p><div className="obstacle-list">{blockers.length ? blockers.map(([type, value]) => <div className="obstacle-row" key={type}><div><strong>{type}</strong><p>{value.fix}</p></div><span>{value.count}<small>мест</small></span></div>) : <p className="empty">В сохранённой проверке замечаний нет. Подтвердите рабочие сценарии перед переходом.</p>}</div><button className="text-button" onClick={onCriteria}>Проверить критерии групп<Icon name="arrow"/></button></section>
    </div>
    {frequentSoftware.length > 0 && <section className="department-section audit-common-issues"><h3>Частые замечания по ПО</h3>
      {frequentSoftware.map(([reason, count]) => <button type="button" className="obstacle-row" key={reason} onClick={() => onReason(reason)}><span className="audit-reason-label">{reason}</span><span>{count}<small>мест <Icon name="arrow"/></small></span></button>)}
    </section>}
    <details className="fleet-map"><summary>Карта рабочих мест<span>{rows.length} мест</span></summary><Mosaic rows={rows} scanKey={scanKey} focus={null} onPick={onPick}/></details>
  </div>;
}
