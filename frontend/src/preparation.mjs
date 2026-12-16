export const mapServerWorkstations = (workstations) => {
    return (workstations || []).map((ws) => {
        const assess = ws.assessment || {};
        const status = {ready: "Готов", upgrade_required: "Частично", blocked: "Не готов"}[assess.status] || "Нет оценки";
        const blockers = (assess.hardware_issues || []).map(text => ({type: "Оборудование", text, fix: "Проверить требования к оборудованию"}));
        for (const issue of assess.blockers || []) {
            blockers.push({type: issue.severity === "software" ? "ПО" : "Ограничение", text: issue.message, fix: "Разобрать причины в карточках рабочих мест"});
        }
        const installed = Array.isArray(ws.installed_software)
            ? ws.installed_software
            : [];

        return {
            fromBackend: true,
            id: ws.workstation_ext_id || ws.workstation_id || `WS-${ws.id}`,
            user: ws.user_fullname || "—",
            department:
                typeof ws.department === "object"
                    ? (ws.department?.name || "—")
                    : (ws.department || "—"),
            os: ws.current_os || "",
            targetOs: assess.target_os_name || "",
            ram: Number(ws.ram_gb) || 0,
            cores: Number(ws.cpu_cores) || 0,
            disk: Number(ws.disk_gb) || 0,
            programs: installed.length,
            installed,
            status,
            wave: assess.wave ? `Волна ${assess.wave}` : "—",
            score: assess.score ?? null,
            blockers,
        };
    });
};

export function groupTasks(rows, actionFor) {
  const groups=new Map();
  for(const row of rows)for(const issue of row.blockers){
    const action=actionFor(issue);
    const name=JSON.stringify([row.department,action]);
    if(!groups.has(name)) groups.set(name,{name,dept:row.department,action,ids:new Set()});
    groups.get(name).ids.add(row.id);
  }
  return [...groups.values()].sort((a,b)=>b.ids.size-a.ids.size);
}

// A missing observation is not evidence of remediation.
export function compareTasks(previous, tasks, rows) {
  const current=new Map(rows.map(row=>[row.id,row]));
  const active=new Map(tasks.map(t=>[t.name,t.ids]));
  const results=[];
  const transfer={};
  for(const task of previous.groups){
    const {name,dept,ids}=task;
    const before=previous.plan[name];
    const remaining=[],clear=[],unknown=[],changed=[];
    for(const id of ids){
      const row=current.get(id);
      if(!row || row.department!==dept || row.status==='Нет оценки') unknown.push(id);
      else if(active.get(name)?.has(id)) remaining.push(id);
      else if(row.blockers.length) changed.push(id);
      else if(row.status==='Готов') clear.push(id);
      else unknown.push(id);
    }
    if(remaining.length && before){
      transfer[name]={...before,status:before.status==='В работе'?'В работе':'К выполнению'};
    }
    results.push({...task,remaining,clear,unknown,changed,before});
  }
  return {results,transfer};
}
