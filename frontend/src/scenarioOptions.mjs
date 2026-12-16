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
