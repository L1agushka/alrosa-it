const prefix = 'alrosa-plan-draft-v1:';
const ttl = 24 * 60 * 60 * 1000;
const keys = ['target', 'software', 'workflows', 'peripherals', 'integrations'];
const conditionStatuses = ['unknown', 'verify', 'confirmed'];
const stepStatuses = ['planned', 'working', 'done'];
const string = (value, max) => typeof value === 'string' && value.length <= max;

export const planDraftKey = (owner, chat, audit) => prefix + JSON.stringify([owner, chat, audit]);

export function readPlanDraft(key) {
  try {
    const raw = sessionStorage.getItem(key);
    if (!raw || raw.length > 40_000) return null;
    const record = JSON.parse(raw);
    if (!Number.isInteger(record.savedAt) || record.savedAt > Date.now() + 60_000 || Date.now() - record.savedAt > ttl) {
      removePlanDraft(key);
      return null;
    }
    if (!Number.isInteger(record.revision) || record.revision < 0) return null;
    const draft = record.draft;
    if (!draft || !keys.every(name=>conditionStatuses.includes(draft[name]?.status) && string(draft[name]?.detail,400))) return null;
    if (!Array.isArray(draft.steps) || draft.steps.length > 20 || !draft.steps.every(step=>
      step && string(step.id,40) && string(step.title,120) && string(step.owner,100)
      && string(step.criteria,280) && stepStatuses.includes(step.status))) return null;
    return record;
  } catch { return null; }
}

export function savePlanDraft(key, revision, draft) {
  try { sessionStorage.setItem(key, JSON.stringify({savedAt:Date.now(),revision,draft})); }
  catch { /* Browser storage is optional. */ }
}

export function removePlanDraft(key) {
  try { sessionStorage.removeItem(key); }
  catch { /* Browser storage is optional. */ }
}

export function clearPlanDrafts() {
  try {
    for (const key of Object.keys(sessionStorage)) if (key.startsWith(prefix)) removePlanDraft(key);
  } catch { /* Logout still succeeds without browser storage. */ }
}
