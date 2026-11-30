/** Project pay distribution (PR-26): allocation lines and their check, and the months the report takes. */

export const pad2 = (n) => String(n).padStart(2, '0');

/** {year, month} as the API's YYYY-MM (BS). */
export const ym = (m) => `${m.year}-${pad2(m.month)}`;

/** The shares' total, to the paisa of a percent. */
export const shareTotal = (lines) => Math.round(lines.reduce((s, l) => s + (Number(l.share) || 0), 0) * 100) / 100;

/** What stops an allocation being saved, or null. No lines: unallocated from that month. */
export function allocationProblem(lines) {
  const used = lines.filter((l) => l.projectId);
  if (used.some((l) => !(Number(l.share) > 0))) return 'Give each project a share above 0%.';
  if (new Set(used.map((l) => l.projectId)).size !== used.length) return 'Choose each project once.';
  if (shareTotal(used) > 100) return `The shares add up to ${shareTotal(used)}%; at most 100%.`;
  return null;
}

export const allocationBody = (employeeId, month, lines) => ({
  employeeId,
  bsYear: month.year,
  bsMonth: month.month,
  lines: lines.filter((l) => l.projectId).map((l) => ({ projectId: l.projectId, share: String(l.share) })),
});

/** "P1 60%, P2 40%" or "Unallocated". */
export const linesText = (lines) => (lines.length ? lines.map((l) => `${l.code} ${Number(l.share)}%`).join(', ') : 'Unallocated');
