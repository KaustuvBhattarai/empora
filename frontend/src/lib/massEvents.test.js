import { describe, expect, it } from 'vitest';
import {
  addRow,
  batchBody,
  batchForm,
  batchReason,
  batchStatus,
  canSubmit,
  categoryOf,
  fieldsOf,
  kindsOf,
  rowMessages,
} from './massEvents';

describe('mass events', () => {
  it('offers position changes and transfers', () => {
    expect(kindsOf('transfer').map((k) => k.value)).toEqual(['transfer', 'manager_change', 'unit_transfer', 'location_transfer']);
    expect(categoryOf('grade_change')).toBe('position');
    expect(categoryOf('status_change')).toBe('position');
    expect(fieldsOf('transfer')).toEqual(['branchId', 'orgUnitId', 'managerId']);
    expect(fieldsOf('level_change')).toEqual(['jobLevel']);
    expect(fieldsOf('status_change')).toEqual(['workerCategoryId']);
    expect(batchStatus('pending').label).toBe('Waiting for approval');
  });

  it('takes the reason from the catalogue when the event has reasons (AD-13)', () => {
    const reasons = [
      { id: 'a', text: 'Re-Appointment', active: true },
      { id: 'b', text: 'Off', active: false },
    ];
    const f = { kind: 'level_change', reason: '', effectiveDate: '2026-12-01', rows: [{ employeeId: 'e1' }] };
    const r = batchReason(f, reasons);
    expect(r).toEqual({ options: [{ value: 'a', label: 'Re-Appointment' }], required: true, selected: null });
    expect(canSubmit(f, r)).toBe(false);
    const chosen = { ...f, reason: 're-appointment ' };
    expect(batchReason(chosen, reasons).selected).toBe('a');
    expect(canSubmit(chosen, batchReason(chosen, reasons))).toBe(true);
    // Without reasons it is typed and may be left out.
    expect(canSubmit(f, batchReason(f, []))).toBe(true);
    expect(canSubmit({ ...f, rows: [] }, batchReason(f, []))).toBe(false);
  });

  it('adds an employee once and sends only the values the event uses', () => {
    let rows = addRow([], { id: 'e1', name: 'Sita', code: 'E1' });
    rows = addRow(rows, { id: 'e1', name: 'Sita', code: 'E1' });
    expect(rows).toHaveLength(1);
    rows = [{ ...rows[0], details: { branchId: 'b2', grade: 'G5', orgUnitId: '' }, note: ' Moved ', file: { id: 'f1' } }];
    expect(batchBody({ kind: 'transfer', reason: ' ', effectiveDate: '2026-12-01', rows })).toEqual({
      kind: 'transfer',
      effectiveDate: '2026-12-01',
      rows: [{ employeeId: 'e1', details: { branchId: 'b2' }, note: 'Moved', fileId: 'f1' }],
    });
  });

  it('reads a saved batch and puts refusals on their rows', () => {
    const f = batchForm({
      id: 'b1',
      kind: 'promotion',
      reason: null,
      effectiveDate: '2026-12-01',
      rows: [{ id: 'r1', employeeId: 'e1', name: 'Sita' }],
    });
    expect(f.rows[0]).toMatchObject({ key: 'r1', employeeId: 'e1', details: {}, note: '', file: null });
    expect(
      rowMessages(
        [
          { path: ['rows', 0], message: 'has left' },
          { employeeId: 'e2', message: 'waiting' },
        ],
        f.rows,
      ),
    ).toEqual({
      e1: 'has left',
      e2: 'waiting',
    });
  });
});
