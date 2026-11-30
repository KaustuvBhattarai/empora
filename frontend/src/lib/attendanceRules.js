/**
 * Each person's attendance rules (AT-10) and the late penalty calculation (AT-3), as Rigo has them: Rigo's names in
 * sentence case, the tabs of Attendance Permission and Rules, and the words of the stored calculation.
 */

/** The switches and channels of a rule, in Rigo's column order. `nullable`: empty follows the company (allowed). */
export const RULE_SWITCHES = [
  { key: 'webClockIn', label: 'Web check in', nullable: true, hint: 'Clock in from a browser.' },
  { key: 'mobileClockIn', label: 'Mobile check in', nullable: true, hint: 'Clock in from the phone app.' },
  { key: 'fieldClockIn', label: 'Field check in', nullable: true, hint: 'A field visit that opens the day clocks in.' },
  {
    key: 'forceGeofence',
    label: 'Geofencing',
    hint: 'A phone or browser punch outside the work location is refused, even for field staff.',
  },
  { key: 'saveLocation', label: 'Save location', hint: 'A phone or browser punch needs the position.' },
  { key: 'noLateReminder', label: 'No late e-mail', hint: 'No late check-in reminder (Settings, Notifications).' },
  {
    key: 'skipInReports',
    label: 'Skip in att report',
    hint: 'Left out of the daily, late and early, and exceptions reports. The register and payroll still count them.',
  },
  { key: 'noAbsentDeduction', label: 'No absent deduction', hint: 'Absent days are not deducted from pay. Unpaid leave still is.' },
  { key: 'skipLatePenalty', label: 'Skip penalty', hint: 'No late penalty is calculated for them.' },
];

/** Their own grace, in place of the late penalty policy's. Empty follows the policy. */
export const RULE_GRACE = [
  { key: 'dayGraceInMin', label: 'Day grace in', max: 240 },
  { key: 'dayGraceOutMin', label: 'Day grace out', max: 240 },
  { key: 'monthGraceInMin', label: 'Month grace in', max: 3000 },
  { key: 'monthGraceOutMin', label: 'Month grace out', max: 3000 },
];

/**
 * Auto OT Rule (AT-23): the person's own overtime rule over the company's attendance policy. Empty follows the company.
 * The statutory limits stay: at most 4 hours a day and 24 a week, at least 1.5 times the hourly wage.
 */
export const OT_RULE_FIELDS = [
  { key: 'otMinThresholdMin', label: 'Overtime after', suffix: ' min', min: 0, max: 240 },
  { key: 'otRoundingMin', label: 'Round down to', suffix: ' min', min: 0, max: 60 },
  { key: 'otCapDayMin', label: 'At most a day', suffix: ' min', min: 0, max: 240 },
  { key: 'otCapWeekMin', label: 'At most a week', suffix: ' min', min: 0, max: 1440 },
  { key: 'multiplier', label: 'Multiplier', prefix: '× ', min: 1.5, max: 5, decimal: true },
];

/** The rule with the empty values left out, or null when it sets nothing (the company's rule). */
export function cleanOtRule(rule) {
  const out = {};
  for (const f of OT_RULE_FIELDS) {
    const v = rule?.[f.key];
    if (v !== null && v !== undefined && v !== '') out[f.key] = Number(v);
  }
  return Object.keys(out).length ? out : null;
}

/** "After 60 min, round to 15 min, × 2" for the list; '' for the company's rule. */
export function otRuleText(rule) {
  const r = cleanOtRule(rule);
  if (!r) return '';
  const parts = [];
  if (r.otMinThresholdMin != null) parts.push(`after ${r.otMinThresholdMin} min`);
  if (r.otRoundingMin != null) parts.push(`round to ${r.otRoundingMin} min`);
  if (r.otCapDayMin != null) parts.push(`at most ${r.otCapDayMin} min a day`);
  if (r.otCapWeekMin != null) parts.push(`at most ${r.otCapWeekMin} min a week`);
  if (r.multiplier != null) parts.push(`× ${r.multiplier}`);
  const text = parts.join(', ');
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Rigo's tabs of Attendance Permission and Rules. */
export const RULE_TABS = [
  { value: 'all', label: 'All' },
  { value: 'web', label: 'Web check in' },
  { value: 'mobile', label: 'Mobile check in' },
  { value: 'field', label: 'Field check in' },
  { value: 'noLateEmail', label: 'No late e-mail' },
  { value: 'skipInReport', label: 'Skip in att report' },
  { value: 'geofence', label: 'Geofencing' },
  { value: 'noAbsentDeduction', label: 'No absent deduction' },
  { value: 'skipPenalty', label: 'Skip penalty' },
];

export const ATT_MODES = [
  { value: 'auto', label: 'Auto' },
  { value: 'manual', label: 'Manual' },
];

/** The rule of someone with no row. */
export function emptyRule() {
  return {
    attendanceMode: 'auto',
    webClockIn: null,
    mobileClockIn: null,
    fieldClockIn: null,
    forceGeofence: false,
    saveLocation: false,
    noLateReminder: false,
    skipInReports: false,
    noAbsentDeduction: false,
    skipLatePenalty: false,
    dayGraceInMin: null,
    dayGraceOutMin: null,
    monthGraceInMin: null,
    monthGraceOutMin: null,
    otPolicy: null,
  };
}

/** "On", "Off", or for a channel nobody set, "On" followed by "(company)". */
export function onOff(rule, key) {
  const v = rule?.[key];
  if (v === null || v === undefined) return RULE_SWITCHES.find((s) => s.key === key)?.nullable ? 'On (company)' : 'Off';
  return v ? 'On' : 'Off';
}

/** "15 / 30 min a day, 45 min a month" style summary of someone's own grace, or '' when all follow the policy. */
export function graceSummary(rule) {
  if (!rule) return '';
  const pair = (a, b) => (a == null && b == null ? null : `${a ?? '–'} in, ${b ?? '–'} out`);
  const day = pair(rule.dayGraceInMin, rule.dayGraceOutMin);
  const month = pair(rule.monthGraceInMin, rule.monthGraceOutMin);
  return [day ? `${day} a day` : null, month ? `${month} a month` : null].filter(Boolean).join('; ');
}

/** The switches that are on (their labels), for a one-line summary. */
export function switchesOn(rule) {
  return RULE_SWITCHES.filter((s) => !s.nullable && rule?.[s.key]).map((s) => s.label);
}

/** The channels switched off for the person. */
export function channelsOff(rule) {
  return RULE_SWITCHES.filter((s) => s.nullable && rule?.[s.key] === false).map((s) => s.label);
}

// ---------------------------------------------------------------- late penalty policy and calculation

export const PENALTY_POLICIES = [
  { value: 'cutoff', label: 'Direct cut-off penalty policy' },
  { value: 'progressive', label: 'Progressive penalty policy' },
];

/** The saved count rule (every N late days cost X days) stays selectable only where it is saved. */
export function policyOptions(savedStyle) {
  return savedStyle === 'count' ? [...PENALTY_POLICIES, { value: 'count', label: 'Count of late days' }] : PENALTY_POLICIES;
}

export const LINE_STATUS = {
  not_sent: { tone: 'warning', label: 'Not sent' },
  sent: { tone: 'success', label: 'Sent' },
  reversed: { tone: 'neutral', label: 'Reversed' },
};

/** A line's status as a tone and Rigo's word; a line of no penalty days that is not sent yet needs nothing. */
export function lineStatus(line) {
  if (line.status === 'not_sent' && !(line.penaltyDays > 0)) return { tone: 'neutral', label: 'No penalty' };
  return LINE_STATUS[line.status] ?? { tone: 'neutral', label: line.statusLabel ?? line.status };
}

export const days = (n) => `${n} ${Number(n) === 1 ? 'day' : 'days'}`;

/** What made the penalty: the counts behind a line, in words. */
export function breakdownText(style, b) {
  if (!b) return '';
  if (style === 'progressive') {
    return [b.lateDays ? `${b.lateDays} late` : null, b.earlyDays ? `${b.earlyDays} early out` : null].filter(Boolean).join(', ');
  }
  const parts = [];
  if (b.irregularDays) parts.push(`${b.irregularDays} irregular day${b.irregularDays === 1 ? '' : 's'}`);
  if (b.veryLateCheckIns) parts.push(`${b.veryLateCheckIns} after the cut-off in`);
  if (b.veryEarlyCheckOuts) parts.push(`${b.veryEarlyCheckOuts} before the cut-off out`);
  if (b.incomplete) parts.push(`${b.incomplete} without check-out`);
  return parts.join(', ');
}

/** Minutes as "1 h 05 min" (or "40 min"); 0 or empty as ''. */
export function minutes(n) {
  const v = Number(n) || 0;
  if (!v) return '';
  if (v < 60) return `${v} min`;
  return `${Math.floor(v / 60)} h ${String(v % 60).padStart(2, '0')} min`;
}

/** Keep slabs sorted by their threshold, without two at the same one. */
export function sortSlabs(slabs, key) {
  const seen = new Set();
  return [...(slabs ?? [])]
    .sort((a, b) => a[key] - b[key])
    .filter((s) => {
      if (seen.has(s[key])) return false;
      seen.add(s[key]);
      return true;
    });
}

/** Rigo's irregular-day slabs as ranges: "4–10 days: 0.5 day" from 4..10 each 0.5. */
export function slabRanges(slabs) {
  const s = sortSlabs(slabs, 'count');
  const out = [];
  for (const x of s) {
    const last = out[out.length - 1];
    if (last && last.days === x.days && last.to + 1 === x.count) last.to = x.count;
    else out.push({ from: x.count, to: x.count, days: x.days });
  }
  return out.map((r) => `${r.from === r.to ? r.from : `${r.from}–${r.to}`} irregular days: ${days(r.days)}`);
}
