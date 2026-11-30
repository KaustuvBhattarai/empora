/**
 * Remote and hybrid work and flexi settlement (AT-22), as RigoHR's Remote work settings, Remote employees, Remote
 * requests and Flexi settlement show them.
 */
export const DAY_NAMES = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const SHORT = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

export const ARRANGEMENTS = [
  { value: 'hybrid', label: 'Hybrid' },
  { value: 'remote', label: 'Remote' },
];
export const CHANNELS = [
  { value: 'mobile', label: 'App' },
  { value: 'web', label: 'Web' },
];

/** "Remote every working day", "Hybrid: Tue, Thu from home" or "Hybrid: no default days". */
export function arrangementText(c) {
  if (!c) return '';
  if (c.arrangement === 'remote') return 'Remote every working day';
  const days = (c.default_days ?? c.defaultDays ?? []).map((d) => SHORT[d]);
  return days.length ? `Hybrid: ${days.join(', ')} from home` : 'Hybrid: no default days';
}

/** "2 a week, 6 a month", "No limit". */
export function limitsText(c) {
  const w = c?.weekly_limit ?? c?.weeklyLimit;
  const m = c?.monthly_limit ?? c?.monthlyLimit;
  const parts = [];
  if (w !== null && w !== undefined) parts.push(`${w} a week`);
  if (m !== null && m !== undefined) parts.push(`${m} a month`);
  return parts.length ? parts.join(', ') : 'No limit';
}

/** The work-from-home form's note: what is used against the limits, and whether one more goes over. */
export function usageNote(me) {
  const c = me?.category;
  if (!c) return null;
  if (me.defaultDay) return `This is already a remote day in ${c.name}. No request is needed.`;
  const u = me.used ?? { week: 0, month: 0 };
  const over = (c.weeklyLimit !== null && u.week + 1 > c.weeklyLimit) || (c.monthlyLimit !== null && u.month + 1 > c.monthlyLimit);
  const used = [];
  if (c.weeklyLimit !== null) used.push(`${u.week} of ${c.weeklyLimit} this week`);
  if (c.monthlyLimit !== null) used.push(`${u.month} of ${c.monthlyLimit} this month`);
  const head = `${c.name}: ${used.length ? used.join(', ') : 'no limit'}.`;
  return over ? `${head} This request goes over the limit; your approver will see that.` : head;
}

/** Minutes as "5 h 20 m", signed when asked ("−2 h"). */
export function hm(min, signed = false) {
  const n = Math.round(Number(min) || 0);
  const a = Math.abs(n);
  const h = Math.floor(a / 60);
  const m = a % 60;
  const body = h && m ? `${h} h ${m} m` : h ? `${h} h` : `${m} m`;
  if (!signed || n === 0) return n < 0 ? `−${body}` : body;
  return `${n < 0 ? '−' : '+'}${body}`;
}

/**
 * What posting does with one row (the server's flexi.plan): a shortfall as whole half days of leave (the rest carried)
 * or carried; a surplus as overtime (when the person may be paid overtime) or carried.
 */
export function settlementPlan(row, shortfall, surplus) {
  const bal = row.balance_min;
  if (bal < 0 && shortfall === 'leave') {
    const half = Math.max(1, Math.floor(row.daily_target_min / 2));
    const halves = Math.floor(-bal / half);
    if (halves) return { action: 'leave', leaveDays: halves / 2, otMin: 0, carriedOut: bal + halves * half };
  }
  if (bal > 0 && surplus === 'ot' && row.ot_eligible) return { action: 'ot', leaveDays: 0, otMin: bal, carriedOut: 0 };
  if (bal === 0) return { action: 'none', leaveDays: 0, otMin: 0, carriedOut: 0 };
  return { action: 'carry', leaveDays: 0, otMin: 0, carriedOut: bal };
}

/** The plan in words for the table. */
export function planText(p) {
  if (p.action === 'leave') {
    const days = `${p.leaveDays} ${p.leaveDays === 1 ? 'day' : 'days'} of leave`;
    return p.carriedOut ? `Deduct ${days}, carry ${hm(p.carriedOut, true)}` : `Deduct ${days}`;
  }
  if (p.action === 'ot') return `Overtime ${hm(p.otMin)}`;
  if (p.action === 'none') return 'Nothing to settle';
  return `Carry ${hm(p.carriedOut, true)}`;
}
