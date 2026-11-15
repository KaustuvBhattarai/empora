import { BS_MONTH_NAMES_EN, bsMonthBounds } from '../../lib/bs-calendar';
import { fmtAd, safeAdToBs } from '../../lib/format';
import { withFilters } from '../../lib/useUrlFilters';

/*
 * Links from a headline number to the people behind it (audit 03 §4). The employee list reads these filters from the
 * URL (EmployeesPage) and the server applies them the way Insights and the group overview count people:
 *   activeOn=YYYY-MM-DD          on the books that day (joined by then, exit date after it)
 *   joinedFrom / joinedTo        join date in the range (or the day the record was created when none is set)
 *   exitedFrom / exitedTo        exit date in the range (or the day the record was marked exited)
 *   branchId, orgUnitId          today's (else the latest) branch and department; orgUnitOnly=true leaves out the
 *                                units below the department
 *   status=all                   everyone, so people who have left are not hidden by the default "active" view
 */

/** `/employees?status=all&…`: the employee list with these filters. */
export function employeesLink(filters) {
  return withFilters('/employees', { status: 'all', ...filters });
}

/** The whole BS month a date falls in, as AD dates: `{ startAd, endAd }` (null outside the calendar table). */
export function bsMonthOf(ad) {
  const bs = ad ? safeAdToBs(ad) : null;
  if (!bs) return null;
  try {
    const b = bsMonthBounds(bs.year, bs.month);
    return { startAd: b.startAd, endAd: b.endAd, label: `${BS_MONTH_NAMES_EN[bs.month - 1]} ${bs.year}` };
  } catch {
    return null;
  }
}

/** A date range in words, in Bikram Sambat: "in Shrawan 2082", "1 Shrawan 2082 to 15 Bhadra 2082", "from …", "until …". */
export function dateRangeText(from, to) {
  if (from && to) {
    const m = bsMonthOf(from);
    if (m && m.startAd === from && m.endAd === to) return `in ${m.label}`;
    return from === to ? `on ${fmtAd(from)}` : `${fmtAd(from)} to ${fmtAd(to)}`;
  }
  if (from) return `from ${fmtAd(from)}`;
  if (to) return `until ${fmtAd(to)}`;
  return '';
}
