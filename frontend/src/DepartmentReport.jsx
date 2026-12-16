import { useMemo } from "react";
import { Panel } from "./ui";
import { download } from "./engine";

const statusOrder = ["Не готов", "Частично", "Нет оценки", "Готов"];
const plural = new Intl.PluralRules("ru");
const stationNoun = {one: "место", few: "места", many: "мест"};
const reasonNoun = {one: "причина", few: "причины", many: "причин"};

export function recommendedAction(issue) {
  if (issue.type === "Оборудование") {
    const requirement = /^(ОЗУ|CPU|Диск): (\d+) \(требуется (\d+)\)$/.exec(issue.text);
    if (requirement) {
      const [, kind, , minimum] = requirement;
      if (kind === "CPU") return `Обеспечить не менее ${minimum} ядер процессора для каждого указанного места.`;
      return `Увеличить ${kind === "ОЗУ" ? "оперативную память" : "объём диска"} до ${minimum} ГБ или выше.`;
    }
  }
  if (issue.text.includes("Список ПО отсутствует")) return "Собрать список используемых программ и повторить проверку.";
  if (issue.text.includes("Уточнить совместимость")) return "Уточнить версию и проверить программу на целевой ОС.";
  if (issue.text.includes("веб-версию")) return "Проверить веб-версию на рабочих сценариях отдела.";
  if (issue.type === "ПО") return "Проверить указанный аналог. При отсутствии замены согласовать исключение или оставить место в текущей среде.";
  return issue.fix;
}

function groupRows(rows) {
  const departments = new Map();
  for (const row of rows) {
    if (!departments.has(row.department)) departments.set(row.department, {name: row.department, stations: [], issues: new Map()});
    const department = departments.get(row.department);
    department.stations.push(row);
    for (const issue of row.blockers) {
      const key = JSON.stringify([row.targetOs, issue.type, issue.text]);
      if (!department.issues.has(key)) department.issues.set(key, { ...issue, targetOs: row.targetOs, stations: new Set() });
      department.issues.get(key).stations.add(row.id);
    }
  }
  return [...departments.values()].sort((a, b) => a.name.localeCompare(b.name, "ru")).map(department => ({
    ...department,
    targets: [...new Set(department.stations.map(row => row.targetOs).filter(Boolean))],
    statuses: statusOrder.map(status => [status, department.stations.filter(row => row.status === status).length]),
    issues: [...department.issues.values()].sort((a, b) => b.stations.size - a.stations.size || a.text.localeCompare(b.text, "ru")),
  }));
}

export default function DepartmentReport({ rows, audit }) {
  const departments = useMemo(() => groupRows(rows), [rows]);
  if (!audit || !departments.length) return null;

  const text = () => [
    `Подробный отчёт по проверке №${audit.id}`, `Версия правил: ${audit.version}`, `ОС по умолчанию: ${audit.target}`,
    "Статус рассчитан по реестру и правилам. Перед переходом проверьте рабочие сценарии, периферию и интеграции.",
    ...departments.map(department => [
      `\n${department.name}`, `Целевая ОС: ${department.targets.join(", ") || audit.target}`,
      `Рабочих мест: ${department.stations.length}. ${department.statuses.map(([status, count]) => `${status}: ${count}`).join(". ")}.`,
      ...department.issues.map((issue, index) => `${index + 1}. ${issue.type}. ${issue.text}\n   Действие: ${recommendedAction(issue)}\n   Места (${issue.stations.size}): ${[...issue.stations].join(", ")}`),
      ...(department.issues.length ? [] : ["Замечаний нет. Подтвердите рабочие сценарии перед переходом."]),
      "Очереди перехода и рабочие места:", ...department.stations.map(row => `   ${row.id} — ${row.status}, ${row.wave}`),
    ].join("\n")),
  ].join("\n");

  return <Panel title="Подробный отчёт по отделам" className="department-report"
    hint="Статус рассчитан по реестру и правилам. Перед переходом проверьте рабочие сценарии, периферию и интеграции."
    action={<button className="ghost-btn" onClick={() => download(`migration-desk-audit-${audit.id}-departments.txt`, text(), "text/plain;charset=utf-8")}>Скачать подробный TXT</button>}>
    {departments.map(department => <details key={department.name}>
      <summary><strong>{department.name}</strong><span>{department.stations.length} {stationNoun[plural.select(department.stations.length)]} · {department.issues.length} {reasonNoun[plural.select(department.issues.length)]}</span></summary>
      <p>Целевая ОС: {department.targets.join(", ") || audit.target}</p>
      <div className="department-statuses">{department.statuses.map(([status, count]) => (
        <span key={status} className={status === "Не готов" && count ? "report-blocked" : ""}>{status}: <strong>{count}</strong></span>
      ))}</div>
      {department.issues.length ? <ol className="department-actions">{department.issues.map(issue => <li key={JSON.stringify([issue.type, issue.text, issue.targetOs])}>
        <strong>{issue.text}</strong><p>{recommendedAction(issue)}</p>
        <small>Места ({issue.stations.size}): {[...issue.stations].join(", ")}</small>
      </li>)}</ol> : <p>Замечаний нет. Подтвердите рабочие сценарии перед переходом.</p>}
    </details>)}
  </Panel>;
}
