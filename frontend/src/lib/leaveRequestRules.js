/**
 * The request rules a leave type carries (LV-8), checked on the apply and assign forms before anything is sent, with the
 * words the server uses when it refuses. The server stays the judge: these only show the reason early.
 *
 * - the days ahead and back a request may start (`max_days_ahead`, `max_days_back`);
 * - the least days of one whole-day request (`min_days`; half days and hours are exempt);
 * - whether a reason is needed (`reason_required`).
 *
 * HR assigning leave to someone else is outside the window and the minimum, as on the server; the reason still applies.
 */

const DAY_MS = 86_400_000;

/** Whole days from `b` to `a` (a - b), both 'YYYY-MM-DD'. */
export function daysBetween(a, b) {
  return Math.round((Date.parse(`${a}T00:00:00Z`) - Date.parse(`${b}T00:00:00Z`)) / DAY_MS);
}

/** The leave types the form offers: what the server listed for the person, plus the type being edited (it may no longer be
 *  offered to new requests). Returns Select data, in the server's order. */
export function typeOptions(eligible, keep = null) {
  const list = Array.isArray(eligible) ? [...eligible] : [];
  if (keep && keep.id && !list.some((t) => t.id === keep.id)) list.push(keep);
  return list.map((t) => ({ value: t.id, label: t.name_en }));
}

/** The chosen type when it is still on offer, else null (the person or the date changed under the form). */
export function stillOffered(eligible, typeId) {
  return Array.isArray(eligible) && eligible.some((t) => t.id === typeId) ? typeId : null;
}

/** Whether the reason must be given. */
export function reasonRequired(type) {
  return !!type?.reason_required;
}

/**
 * The problems with a request against its type's rules, as [{field, message}] ("from" for the window, "days" for the
 * minimum). `assign`: HR is assigning for someone else, so the window and the minimum do not apply.
 */
export function windowAndMinimum(type, { from, today, days = null, wholeDay = true, assign = false }) {
  if (!type || assign) return [];
  const out = [];
  if (from && today) {
    const gap = daysBetween(from, today);
    if (type.max_days_ahead != null && gap > type.max_days_ahead) {
      out.push({ field: 'from', message: `${type.name_en} can be requested at most ${type.max_days_ahead} day(s) ahead` });
    } else if (type.max_days_back != null && -gap > type.max_days_back) {
      out.push({ field: 'from', message: `${type.name_en} can be requested at most ${type.max_days_back} day(s) back` });
    }
  }
  const least = Number(type.min_days) || 0;
  if (wholeDay && least > 0 && days != null && days < least) {
    out.push({ field: 'days', message: `${type.name_en} needs at least ${least} day(s) per request` });
  }
  return out;
}

/** The message for one field of `windowAndMinimum`, or null. */
export function ruleMessage(problems, field) {
  return problems.find((p) => p.field === field)?.message ?? null;
}
