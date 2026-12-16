const normalize=value=>String(value??'').normalize('NFKC').toLowerCase().replace(/ё/g,'е').replace(/\s+/g,' ').trim();

export function lookup(rows,term){
  const query=normalize(term);
  if(!query)return rows;
  return rows.filter(row=>[row.id,row.user,row.department,...row.installed].some(s=>normalize(s).includes(query)));
}

export function softwareGroups(rows){
  const grouped=new Map(), families=new Map();
  for(const row of rows){
    for(const app of row.installed){
      const family=normalize(app).replace(/\s+(?:v|версия\s*)?\d+(?:\.\d+)*$/u,'');
      if(!families.has(family))families.set(family,new Set());
      families.get(family).add(app);
    }
  }
  for(const row of rows)for(const issue of row.blockers){
    if(issue.type!=='ПО')continue;
    const name=issue.text.split(' · ')[0];
    if(!row.installed.includes(name))continue;
    const key=JSON.stringify([row.department,name.toLowerCase()]);
    const family=normalize(name).replace(/\s+(?:v|версия\s*)?\d+(?:\.\d+)*$/u,'');
    if(!grouped.has(key))grouped.set(key,{department:row.department,software:name,ids:new Map(),reasons:new Set(),
      variants:[...(families.get(family)??[])],unknown:false});
    const item=grouped.get(key);
    item.ids.set(row.id,row);
    item.reasons.add(issue.text);
    item.unknown ||= issue.text.includes('Уточнить совместимость');
  }
  return [...grouped.values()].sort((a,b)=>b.ids.size-a.ids.size||a.software.localeCompare(b.software,'ru'));
}
