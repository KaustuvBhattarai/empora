import { describe, expect, it } from 'vitest';
import {
  canApplyYearEnd,
  canCancelPayout,
  carryNote,
  closingSavedMessage,
  EMPTY_EXCEPTION,
  encashNote,
  exceptionBody,
  exceptionQuery,
  exceptionReady,
  importCheckSummary,
  importDoneMessage,
  lastEndedMonth,
  monthEndQuery,
  monthEndTypeOptions,
  problemPage,
  reasonOk,
  yearEndAppliedMessage,
  yearEndConfirmMessage,
  yearEndRows,
} from './leaveReview';

describe('sandwich exceptions', () => {
  const ok = { appliesTo: 'all', employeeId: null, from: '2026-09-20', to: '2026-09-25', note: ' Teej week ' };

  it('needs dates in order and a note', () => {
    expect(exceptionReady(EMPTY_EXCEPTION)).toBe(false);
    expect(exceptionReady(ok)).toBe(true);
    expect(exceptionReady({ ...ok, from: '2026-09-26' })).toBe(false);
    expect(exceptionReady({ ...ok, from: '2026-09-25' })).toBe(true);
    expect(exceptionReady({ ...ok, note: '   ' })).toBe(false);
    expect(exceptionReady(undefined)).toBe(false);
  });

  it('needs the employee when it is for one person', () => {
    expect(exceptionReady({ ...ok, appliesTo: 'employee' })).toBe(false);
    expect(exceptionReady({ ...ok, appliesTo: 'employee', employeeId: 'e1' })).toBe(true);
  });

  it('sends no employee for everyone, and the trimmed note', () => {
    expect(exceptionBody(ok)).toEqual({ from: '2026-09-20', to: '2026-09-25', note: 'Teej week' });
    expect(exceptionBody({ ...ok, appliesTo: 'employee', employeeId: 'e1' })).toEqual({
      from: '2026-09-20',
      to: '2026-09-25',
      note: 'Teej week',
      employeeId: 'e1',
    });
    // Switching back to everyone after picking someone must not leak the old employee.
    expect(exceptionBody({ ...ok, appliesTo: 'all', employeeId: 'e1' })).not.toHaveProperty('employeeId');
  });

  it('filters the list by what is set', () => {
    expect(exceptionQuery({ from: '', to: '', employeeId: '' })).toEqual({});
    expect(exceptionQuery({ from: '2026-09-01', to: '', employeeId: 'e1' })).toEqual({ from: '2026-09-01', employeeId: 'e1' });
    expect(exceptionQuery(undefined)).toEqual({});
  });
});

describe('year-end review', () => {
  const rows = [
    { id: 1, applied: false, encashed: 20, lapsed: 0 },
    { id: 2, applied: true, encashed: 10, lapsed: 5 },
    { id: 3, applied: false, encashed: 0, lapsed: 2 },
    { id: 4, applied: true, encashed: 0, lapsed: 0 },
  ];
  const ids = (show) => yearEndRows(rows, show).map((r) => r.id);

  it('shows what is still to apply by default', () => {
    expect(ids('pending')).toEqual([1, 3]);
    expect(ids('unknown')).toEqual([1, 3]);
  });

  it('shows paid-out rows, lapsing rows that are not yet applied, or everything', () => {
    expect(ids('paid')).toEqual([1, 2]);
    expect(ids('lapse')).toEqual([3]);
    expect(ids('all')).toEqual([1, 2, 3, 4]);
    expect(yearEndRows(null, 'all')).toEqual([]);
  });

  it('notes the carry-forward limit or expiry', () => {
    expect(carryNote({ carryCap: 90 })).toBe('limit 90');
    expect(carryNote({ carryCap: null })).toBe('no limit');
    expect(carryNote({ carryCap: 90, carriedExpiresOn: '2026-12-01' }, (d) => `on ${d}`)).toBe('expires on 2026-12-01');
  });

  it('notes why nothing is paid out, or the limit', () => {
    expect(encashNote({ encashable: false, encashCap: 20 })).toBe('not paid at year end');
    expect(encashNote({ encashable: true, encashCap: 0 })).toBe('not paid at year end');
    expect(encashNote({ encashable: true, encashCap: 20 })).toBe('limit 20');
    expect(encashNote({ encashable: true, encashCap: null })).toBe('no limit');
  });

  it('words the result and the confirmation', () => {
    const summary = { carriedDays: 90, encashedDays: 20, lapsedDays: 0.5, employees: 1 };
    expect(yearEndAppliedMessage({ postings: 3, summary })).toBe(
      '3 ledger entries posted: 90 days carried forward, 20 paid out, 0.5 lapsed.',
    );
    expect(yearEndAppliedMessage({ postings: 1, summary })).toContain('1 ledger entry posted');
    expect(yearEndConfirmMessage(summary)).toContain('90 days carry forward, 20 days are paid out and 0.5 days lapse for 1 employee.');
    expect(yearEndConfirmMessage(null)).toBe('');
  });

  it('can be applied only while something is pending', () => {
    expect(canApplyYearEnd({ pending: 2 })).toBe(true);
    expect(canApplyYearEnd({ pending: 0 })).toBe(false);
    expect(canApplyYearEnd(undefined)).toBe(false);
  });

  it('needs a reason of three characters, and only waiting pay-outs can be stopped', () => {
    expect(reasonOk('  ab ')).toBe(false);
    expect(reasonOk(' abc ')).toBe(true);
    expect(reasonOk(null)).toBe(false);
    expect(canCancelPayout({ status: 'pending' })).toBe(true);
    expect(canCancelPayout({ status: 'paid' })).toBe(false);
    expect(canCancelPayout(null)).toBe(false);
  });
});

describe('month-end view', () => {
  it('opens on the last ended month, across the year start', () => {
    expect(lastEndedMonth({ year: 2083, month: 8 })).toEqual({ year: 2083, month: 7 });
    expect(lastEndedMonth({ year: 2083, month: 1 })).toEqual({ year: 2082, month: 12 });
  });

  it('offers paid balance types, not event leave', () => {
    const types = [
      { id: 'a', name_en: 'Annual leave', code: 'HOME', paid: true, event_days: null },
      { id: 'b', name_en: 'Unpaid', code: 'LWP', paid: false },
      { id: 'c', name_en: 'Mourning', code: 'MOURNING', paid: true, event_days: 13 },
      { id: 'd', name_en: 'Sick', code: 'SICK', paid: true },
    ];
    expect(monthEndTypeOptions(types)).toEqual([
      { value: 'a', label: 'Annual leave (HOME)' },
      { value: 'd', label: 'Sick (SICK)' },
    ]);
    expect(monthEndTypeOptions(undefined)).toEqual([]);
  });

  it('builds the grid query with the optional filters', () => {
    const month = { year: 2083, month: 7 };
    expect(monthEndQuery({ typeId: 't', month })).toEqual({ typeId: 't', bsYear: 2083, bsMonth: 7 });
    expect(monthEndQuery({ typeId: 't', month, branchId: 'b', orgUnitId: 'u' })).toEqual({
      typeId: 't',
      bsYear: 2083,
      bsMonth: 7,
      branchId: 'b',
      orgUnitId: 'u',
    });
  });

  it('summarises the import check', () => {
    expect(importCheckSummary(null)).toBeNull();
    expect(importCheckSummary({ ok: true, count: 1, totals: [{ code: 'HOME', before: '10.000', after: '12.5' }] })).toEqual({
      ok: true,
      text: '1 row ready. HOME: 10 → 12.5 days',
    });
    expect(importCheckSummary({ ok: true, count: 4, totals: [] })).toEqual({ ok: true, text: '4 rows ready.' });
    expect(importCheckSummary({ ok: false, count: 5, errors: 2 })).toEqual({ ok: false, text: '2 of 5 rows have problems' });
  });

  it('pages the problems and words the results', () => {
    const problems = Array.from({ length: 17 }, (_, i) => ({ row: i + 2, text: 'x' }));
    const p = problemPage(problems);
    expect(p.shown).toHaveLength(15);
    expect(p.more).toBe(2);
    expect(problemPage([]).more).toBe(0);
    expect(importDoneMessage({ posted: 1, unchanged: 3 })).toBe('1 balance posted; 3 already right.');
    expect(importDoneMessage({ posted: 2, unchanged: 0 })).toBe('2 balances posted; 0 already right.');
    expect(closingSavedMessage({ posted: 1, asOf: '2026-12-01' }, (d) => `on ${d}`)).toBe('1 balance set as of on 2026-12-01.');
  });
});
