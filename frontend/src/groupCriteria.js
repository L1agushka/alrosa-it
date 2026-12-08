import { defaultCriteria } from "./engine";
import { rebaseEdits } from "./policyEdits";

export function policyValues(settings = {}) {
  return {
    target_os: settings.target_os ?? null,
    minRam: settings.minRam ?? null,
    minCores: settings.minCores ?? null,
    minDisk: settings.minDisk ?? null,
    maxGap: settings.maxGap ?? defaultCriteria.maxGap,
    weights: settings.weights ?? defaultCriteria.weights,
  };
}

export function effectiveCriteria(settings, profiles, fallbackTarget) {
  const values = policyValues(settings);
  const os = profiles.find(profile => profile.name === (values.target_os || fallbackTarget));
  return {
    ...values,
    minRam: Math.max(values.minRam ?? 0, os?.min_ram_gb ?? defaultCriteria.minRam),
    minCores: Math.max(values.minCores ?? 0, os?.min_cpu_cores ?? defaultCriteria.minCores),
    minDisk: Math.max(values.minDisk ?? 0, os?.min_disk_gb ?? defaultCriteria.minDisk),
  };
}

export function rebasePolicyDraft(draft, saved) {
  const base = policyValues(saved.settings);
  const { weights: initialWeights, ...initial } = draft.base;
  const { weights: draftWeights, ...mine } = draft.values;
  const { weights: latestWeights, ...latest } = base;
  const fields = rebaseEdits(initial, mine, latest);
  const weights = rebaseEdits(initialWeights, draftWeights, latestWeights);
  return {
    base, revision: saved.settings_revision,
    values: { ...fields.values, weights: weights.values },
    conflicts: [...fields.conflicts, ...weights.conflicts],
  };
}
