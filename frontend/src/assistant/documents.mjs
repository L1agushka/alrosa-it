export const documentTypes = '.pdf,.docx,.txt,.md';

export function checkDocuments(files, selected) {
  if (files.length + selected.length > 5) return 'К вопросу можно прикрепить до пяти документов.';
  if (files.some(f => !/\.(pdf|docx|txt|md)$/i.test(f.name))) return 'Выберите документы PDF, DOCX, TXT или MD. Реестр CSV или XLSX загружайте отдельно.';
  if (files.some(f => !f.size || f.size > 900 * 1024)) return 'Выберите непустые файлы до 900 КБ каждый.';
  const names = [...selected.filter(f => f.file), ...files].map(f => f.name);
  if (new Set(names).size !== names.length) return 'В списке уже есть файл с таким именем.';
  return '';
}

export function materialDate(input){
  if(!input)return 'Общий';
  const stamp=new Date(/(Z|[+-]\d\d:\d\d)$/i.test(input)?input:input+'Z');
  return Number.isNaN(stamp.valueOf())?'Дата неизвестна':stamp.toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short'});
}

// Only compare single quantities in otherwise identical lines. A change is not a policy decision.
export function changedLimits(diff){
  const index=new Map();
  const matches=[];
  diff.forEach((rows,side)=>{
    for(const row of rows){
      const normalized=row.value.toLowerCase().replace(/\s+/g,' ').trim();
      const quantities=[...normalized.matchAll(/(\d+(?:[.,]\d+)?)\s*(гб|мб|тб|gb|mb|tb|ядер|ядра|ядро|%)(?![а-яa-z])/gu)];
      if(quantities.length!==1)continue;
      const [match]=quantities;
      const key=normalized.slice(0,match.index)+'#'+match[2]+normalized.slice(match.index+match[0].length);
      const pair=index.get(key)??[[],[]];
      pair[side].push({...row,number:Number(match[1].replace(',','.'))});
      index.set(key,pair);
    }
  });
  for(const [a,b] of index.values()){
    if(a.length===1&&b.length===1&&a[0].number!==b[0].number)matches.push([a[0],b[0]]);
  }
  return matches;
}
