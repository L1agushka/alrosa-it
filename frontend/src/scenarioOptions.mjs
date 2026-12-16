export function changeScenario(form, field, value) {
  const next = {...form, [field]: value};
  if (field === 'department') next.software = '';
  if (field === 'software' || !next.software) next.replacement = '';
  return next;
}

export function readinessDelta(changes) {
  return {
    entered: changes.filter(row => row.before !== 1 && row.after === 1).length,
    left: changes.filter(row => row.before === 1 && row.after !== 1).length,
  };
}

export function variantView({options, price_kopecks, before, after, count}) {
  const form = Object.fromEntries(['department','software','replacement','ram','minimum_ram']
    .map(key => [key,String(options[key]??'')]));
  const label=[form.department||'Все отделы',form.ram&&'ОЗУ до '+form.ram+' ГБ',
    form.minimum_ram&&'Порог '+form.minimum_ram+' ГБ',form.software&&form.software+' → '+form.replacement]
    .filter(Boolean).join(' · ');
  return {form,label,before,after,count,price:price_kopecks==null?'':String(price_kopecks/100),
    total:price_kopecks==null || form.minimum_ram ? null : price_kopecks*count,
    gain:after[0]-before[0]};
}

export function affordable(variants, budget) {
  if(!budget || Number(budget)<0) return null;
  return variants.filter(v=>v.total!==null && v.total<=Math.round(Number(budget)*100) && v.gain>0)
    .sort((a,b)=>b.gain-a.gain || a.total-b.total)[0]??null;
}

export function taskProgress(tasks, plan, today) {
  const done=tasks.filter(t=>plan[t.name]?.status==='Проверено').length;
  const late=tasks.filter(t=>{
    const entry=plan[t.name];
    return entry?.date && entry.date<today && entry.status!=='Проверено';
  });
  return {done,late};
}
