/**
 * Opening leave balances at go-live (AD-3, Rigo's Initial Setup › Opening Leaves and Workdays). The go-live month is a
 * BS month ('YYYY-MM'): Empora runs leave from its first day, and the import posts Rigo's figures the day before.
 */
import { BS_MONTH_NAMES_EN } from './bs-calendar';

/** 'YYYY-MM' of a BS year and month, or null. */
export function goLiveMonth(year, month) {
  const y = Number(year);
  const m = Number(month);
  if (!Number.isInteger(y) || y < 2000 || y > 2200 || !Number.isInteger(m) || m < 1 || m > 12) return null;
  return `${y}-${String(m).padStart(2, '0')}`;
}

/** "Poush 2083" for '2083-09'. */
export function goLiveText(value) {
  const m = /^(\d{4})-(\d{2})$/.exec(value ?? '');
  if (!m) return '—';
  return `${BS_MONTH_NAMES_EN[Number(m[2]) - 1]} ${m[1]}`;
}

/** Select data for the twelve BS months, Baishakh first. */
export const MONTH_OPTIONS = BS_MONTH_NAMES_EN.map((label, i) => ({ value: String(i + 1), label }));

/** The state of an imported row as a dot and a word. */
export function openingState(state) {
  return state === 'locked' ? { tone: 'neutral', label: 'Locked' } : { tone: 'success', label: 'Imported' };
}

/** What the import button says after the dry run. */
export function importLabel(preview) {
  const n = preview?.rows?.length ?? 0;
  if (!preview || preview.errors?.length) return 'Import';
  return n === 1 ? 'Import 1 row' : `Import ${n} rows`;
}

/** Errors by row for the preview, one line each. */
export function errorLines(errors) {
  return (errors ?? []).map((e) => `Row ${e.row}: ${e.message}`);
}

/** Days as shown in the tables: up to 3 decimals, no trailing zeros. */
export function days(v) {
  const n = Number(v ?? 0);
  return Number.isFinite(n) ? String(Math.round(n * 1000) / 1000) : '—';
}
