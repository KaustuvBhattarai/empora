/**
 * Job architecture (docs/rigo-parity/10-admin.md AD-11): the levels a job title is open to, its family, category and
 * order, as Rigo's Organization Structure has them. Pure, so it is unit-tested (jobArchitecture.test.js).
 */

/** Rigo's job type of a level. */
export const JOB_TYPES = [
  { value: 'clerical', label: 'Clerical' },
  { value: 'non_clerical', label: 'Non-clerical' },
];

/** Rigo's category of a job title (blank is shown as a dash, as in Rigo). */
export const TITLE_CATEGORIES = [
  { value: 'administration', label: 'Administration' },
  { value: 'technical', label: 'Technical' },
];

export const jobTypeLabel = (v) => JOB_TYPES.find((t) => t.value === v)?.label ?? '—';
export const categoryLabel = (v) => TITLE_CATEGORIES.find((t) => t.value === v)?.label ?? '—';

const byRank = (a, b) => (a.rank ?? 1e9) - (b.rank ?? 1e9) || a.name_en.localeCompare(b.name_en);

/** The names of a title's levels in rank order; ids no longer in the list are left out. */
export function levelNames(levelIds, levels) {
  const ids = new Set(levelIds ?? []);
  return [...(levels ?? [])]
    .filter((l) => ids.has(l.id))
    .sort(byRank)
    .map((l) => l.name_en);
}

/** A title's levels for a table cell: the first `shown` names, then "+N more" (a title on 8 levels: "Senior Level +7 more"). */
export function levelsSummary(levelIds, levels, shown = 1) {
  const names = levelNames(levelIds, levels);
  if (!names.length) return 'Any level';
  const head = names.slice(0, shown).join(', ');
  return names.length > shown ? `${head} +${names.length - shown} more` : head;
}

/** The options of the levels checklist: active levels in rank order, and those the title already has even if switched off. */
export function levelChoices(levels, levelIds) {
  const have = new Set(levelIds ?? []);
  return [...(levels ?? [])]
    .filter((l) => l.active !== false || have.has(l.id))
    .sort(byRank)
    .map((l) => ({ value: l.id, label: l.active === false ? `${l.name_en} (inactive)` : l.name_en }));
}

/**
 * The level names a person with this job title may hold, or null when any level fits: the title is not in the list,
 * or it names no levels. The title is matched on its name, as people keep the text Rigo gave.
 */
export function titleLevelNames(designations, levels, title) {
  const k = String(title ?? '')
    .trim()
    .toLowerCase();
  if (!k) return null;
  const t = (designations ?? []).find((d) => d.name_en.trim().toLowerCase() === k);
  const names = t ? levelNames(t.level_ids, levels) : [];
  return names.length ? names : null;
}

/** Whether a person's level is outside their title's levels (never when either is blank or any level fits). */
export function levelOutsideTitle(allowed, level) {
  if (!allowed || !level) return false;
  const k = String(level).trim().toLowerCase();
  return !allowed.some((n) => n.trim().toLowerCase() === k);
}

/** What is sent to save a job family: blanks as null, the name trimmed. */
export function familyBody(d) {
  const out = { nameEn: String(d.nameEn ?? '').trim(), code: String(d.code ?? '').trim() || null };
  if (d.id && d.active !== undefined) out.active = !!d.active;
  return out;
}
