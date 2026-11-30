/**
 * Pay run states in Rigo's words (server: empora/payroll/period_order.py run_state): Open with "N / M saved",
 * Submitted, Approved, Closed; publishing the payslips is a separate step with its own state.
 */

const TONES = { open: 'warning', submitted: 'info', approved: 'success', closed: 'success', cancelled: 'neutral' };

/** The tone of a run state (dot colour). */
export function runStateTone(state) {
  return TONES[state?.state] ?? 'neutral';
}

/** "Open, 206 / 214 saved", "Submitted", "Closed"; the saved count only while the run is open. */
export function runStateText(state) {
  if (!state) return '—';
  if (state.state !== 'open' || state.saved == null) return state.label;
  if (state.total == null) return state.saved ? `${state.label}, ${state.saved} saved` : state.label;
  return `${state.label}, ${state.saved} / ${state.total} saved`;
}

/** The payslips of a closed run: "Published" or "Not published"; nothing before the run is closed. */
export function payslipsText(state) {
  if (state?.payslips === 'published') return 'Published';
  if (state?.payslips === 'not_published') return 'Not published';
  return null;
}

/** Why a regular run was refused for a month (409 earlier_period_open / later_period_locked), or null. */
export function periodRefusal(error) {
  const code = error?.details?.code;
  if (code !== 'earlier_period_open' && code !== 'later_period_locked') return null;
  return { code, message: error.message, bsYear: error.details.bsYear, bsMonth: error.details.bsMonth, runId: error.details.runId ?? null };
}
