export const documentTypes = '.pdf,.docx,.txt,.md';

export function checkDocuments(files, selected) {
  if (files.length + selected.length > 5) return 'К вопросу можно прикрепить до пяти документов.';
  if (files.some(f => !/\.(pdf|docx|txt|md)$/i.test(f.name))) return 'Выберите документы PDF, DOCX, TXT или MD. Реестр CSV или XLSX загружайте отдельно.';
  if (files.some(f => !f.size || f.size > 900 * 1024)) return 'Выберите непустые файлы до 900 КБ каждый.';
  const names = [...selected.filter(f => f.file), ...files].map(f => f.name);
  if (new Set(names).size !== names.length) return 'В списке уже есть файл с таким именем.';
  return '';
}
