/** Helpers for the pay run's unpaid days and overtime lists (PP-9). */

const OT_NAMES = { to_pay: 'To be paid', posted: 'Posted', waiting: 'Waiting approval' };

/** "Attendance locked 12 Bhadra 2083 by Asha; last device sync 12 Bhadra 2083; 610 of 620 days processed". */
export function cutoffText(c, fmtDate) {
  const parts = [];
  parts.push(
    c.attendanceLockedAt
      ? `Attendance locked ${fmtDate(c.attendanceLockedAt)}${c.attendanceLockedBy ? ` by ${c.attendanceLockedBy}` : ''}`
      : 'Attendance not locked yet',
  );
  parts.push(c.lastDeviceSync ? `last device sync ${fmtDate(c.lastDeviceSync)}` : 'no device sync yet');
  parts.push(`${c.daysProcessed} of ${c.daysExpected} days processed`);
  return parts.join('; ');
}

/** A segment label with the hours, e.g. "To be paid · 2.00 h". */
export function overtimeLabel(state, counts) {
  const name = OT_NAMES[state] ?? state;
  return counts ? `${name} · ${counts.hours} h` : name;
}

/** The dates of a waiting request: one date, or from–to. */
export function requestDates(r, fmtDate) {
  return r.from === r.until ? fmtDate(r.from) : `${fmtDate(r.from)} to ${fmtDate(r.until)}`;
}
