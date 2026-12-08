export function rebaseEdits(base, draft, latest) {
  const values = { ...latest };
  const conflicts = [];
  for (const [field, mine] of Object.entries(draft)) {
    if (mine === base[field]) continue;
    if (latest[field] !== base[field] && latest[field] !== mine) conflicts.push(field);
    values[field] = mine;
  }
  return { values, conflicts };
}

export function revisionHeader(revision) {
  return revision ? { "If-Match": `"${revision}"` } : {};
}
