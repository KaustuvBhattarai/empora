import { describe, expect, it } from 'vitest';
import { addRow, batchBody, batchForm, batchStatus, categoryOf, fieldsOf, kindsOf, rowMessages } from './massEvents';

describe('mass events', () => {
  it('offers position changes and transfers', () => {
    expect(kindsOf('transfer').map((k) => k.value)).toEqual(['transfer', 'manager_change']);
    expect(categoryOf('grade_change')).toBe('position');
    expect(fieldsOf('transfer')).toEqual(['branchId', 'orgUnitId', 'managerId']);
    expect(batchStatus('pending').label).toBe('Waiting for approval');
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
