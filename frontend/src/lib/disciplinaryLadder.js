// The disciplinary ladder (CH-18), as RigoHR's Disciplinary Action: Counselling, Verbal warning, Written warning
// (First, Second, Third), Take action, then Close. Pure helpers for the page and its forms.

export const LADDER_TABS = [
  { value: 'open', label: 'Open' },
  { value: 'counselling', label: 'Counselling' },
  { value: 'verbal', label: 'Verbal' },
  { value: 'written', label: 'Written' },
  { value: 'action', label: 'Take action' },
  { value: 'closed', label: 'Closed' },
];
export const LADDER_LABEL = Object.fromEntries(LADDER_TABS.map((t) => [t.value, t.label]));

export const DEFAULT_LADDER = {
  names: { counselling: 'Counselling', verbal: 'Verbal warning', written: 'Written warning', action: 'Take action' },
  writtenLevels: ['First', 'Second', 'Third'],
};

// Who the step names, as RigoHR's forms ask it.
export const BY_LABEL = { counselling: 'Counselled by', verbal: 'In presence of', written: 'Issued by', action: 'Authorised by' };
export const DELIVERY = [
  { value: 'email', label: 'E-mail' },
  { value: 'in_person', label: 'In person' },
];
export const EFFECTS = [
  { value: 'none', label: 'None' },
  { value: 'suspension', label: 'Suspension' },
  { value: 'termination', label: 'Termination' },
  { value: 'stop_promotion', label: 'Stop promotions' },
  { value: 'grade_stop', label: 'Grade stop' },
];
// Dated blocks taken with Take action; suspension and termination are decided with Decide.
export const BLOCK_EFFECTS = ['stop_promotion', 'grade_stop'];
export const DECIDE_EFFECTS = ['suspension', 'termination'];

/** The tabs with their plain counts: "Written 2". */
export function tabData(counts) {
  return LADDER_TABS.map((t) => ({ value: t.value, label: `${t.label} ${counts?.[t.value] ?? 0}` }));
}

/** The step options, named as the company names its stages. */
export function stepOptions(ladder) {
  const n = { ...DEFAULT_LADDER.names, ...(ladder?.names ?? {}) };
  return [
    { value: 'counselling', label: n.counselling },
    { value: 'verbal', label: n.verbal },
    { value: 'written', label: n.written },
    { value: 'action', label: n.action },
    { value: 'close', label: 'Close' },
  ];
}

/** The written warning level that comes next (1-based): one past the highest given, at most the last level. */
export function nextWrittenLevel(steps, levels) {
  const given = (steps ?? []).filter((s) => s.kind === 'written').map((s) => s.level ?? 0);
  const top = given.length ? Math.max(...given) : 0;
  return Math.min(top + 1, Math.max(levels?.length ?? 1, 1));
}

/** The step a case most likely takes next: one rung up, staying on Written until its levels are used. */
export function nextStep(rung, steps, levels) {
  if (rung === 'written') {
    const given = (steps ?? []).filter((s) => s.kind === 'written').map((s) => s.level ?? 0);
    const top = given.length ? Math.max(...given) : 0;
    return top < (levels?.length ?? 0) ? 'written' : 'action';
  }
  return { open: 'counselling', counselling: 'verbal', verbal: 'written', action: 'close' }[rung] ?? 'counselling';
}

export function stepForm(kind, { today, steps, levels } = {}) {
  return {
    kind,
    date: today ?? null,
    by: '',
    note: '',
    level: kind === 'written' ? nextWrittenLevel(steps, levels) : null,
    delivery: null,
    stageId: null,
    effectiveFrom: null,
    effectiveTo: null,
    file: null,
    force: false,
  };
}

/** Whether the form has what its step needs (a written warning its level and delivery; an action its stage and dates). */
export function stepReady(f) {
  if (!f?.date || !f.note.trim()) return false;
  if (f.kind === 'written') return !!f.level && !!f.delivery;
  if (f.kind === 'action') return !!f.stageId && !!f.effectiveFrom && !!f.effectiveTo && f.effectiveTo >= f.effectiveFrom;
  return true;
}

export function stepBody(f) {
  const b = { kind: f.kind, date: f.date, note: f.note.trim() };
  if (f.kind !== 'close' && f.by.trim()) b.by = f.by.trim();
  if (f.kind === 'written') Object.assign(b, { level: f.level, delivery: f.delivery });
  if (f.kind === 'action')
    Object.assign(b, { stageId: f.stageId, effectiveFrom: f.effectiveFrom, effectiveTo: f.effectiveTo, force: f.force });
  if (f.file?.id && f.kind !== 'close') b.fileId = f.file.id;
  return b;
}

/** The stage names and written levels as saved: trimmed, empty levels left out, default names kept for blanks. */
export function ladderBody(ladder) {
  const names = Object.fromEntries(Object.entries(DEFAULT_LADDER.names).map(([k, d]) => [k, (ladder?.names?.[k] ?? '').trim() || d]));
  const levels = (ladder?.writtenLevels ?? []).map((l) => l.trim()).filter(Boolean);
  return { names, writtenLevels: levels.length ? levels : DEFAULT_LADDER.writtenLevels };
}

/** The list query from the page's filters, without empty values. */
export function caseQuery(f) {
  const q = { ladder: LADDER_LABEL[f.tab] ? f.tab : 'open' };
  for (const k of ['from', 'to', 'employeeId', 'title', 'level', 'designation']) {
    const v = (f[k] ?? '').trim();
    if (v) q[k] = v;
  }
  return q;
}
