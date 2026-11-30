import { describe, expect, it } from 'vitest';
import {
  levelState,
  noteOk,
  pendingOnText,
  progressText,
  requestState,
  stateTabLabel,
  TRACKER_STATES,
  trackerFiltered,
  trackerParams,
  trackerStateOf,
} from './approvalTracker';

describe('approval tracker', () => {
  it("has RigoHR's states in its order and falls back to Pending", () => {
    expect(TRACKER_STATES.map((s) => s.label)).toEqual([
      'Pending',
      'Waiting additional approval',
      'Approval overdue',
      'Event crossed',
      'Approved',
      'Rejected or cancelled',
    ]);
    expect(trackerStateOf('overdue')).toBe('overdue');
    expect(trackerStateOf('nope')).toBe('pending');
    expect(stateTabLabel('crossed', { crossed: 2 })).toBe('Event crossed (2)');
    expect(stateTabLabel('approved', undefined)).toBe('Approved');
  });

  it('builds the query from the filters that are set', () => {
    expect(trackerParams({ state: 'approved', page: 2, employeeId: '', branchId: 'b1' }, 50)).toEqual({
      state: 'approved',
      page: 2,
      pageSize: 50,
      branchId: 'b1',
    });
    expect(trackerParams({ objectType: 'ot_request', leaveTypeId: 'lt' }, 25)).toEqual({
      state: 'pending',
      page: 1,
      pageSize: 25,
      objectType: 'ot_request',
    });
    expect(trackerParams({ objectType: 'leave_request', leaveTypeId: 'lt' }, 25).leaveTypeId).toBe('lt');
    expect(trackerFiltered({ state: 'approved', page: 3 })).toBe(false);
    expect(trackerFiltered({ from: '2026-11-01' })).toBe(true);
  });

  it('names levels, states and who a request waits on', () => {
    expect(
      progressText([
        { level: 1, state: 'approved' },
        { level: 2, state: 'pending' },
        { level: 3, state: 'skipped' },
      ]),
    ).toBe('L1 approved, L2 pending, L3 not reached');
    expect(levelState('waiting').tone).toBe('neutral');
    expect(requestState('rejected')).toEqual({ label: 'Rejected', tone: 'danger' });
    expect(pendingOnText({ pendingOn: [{ name: 'Mina' }, { name: 'Ravi' }] })).toBe('Mina, Ravi');
    expect(pendingOnText({ pendingOn: [] })).toBe('—');
    expect(noteOk('  ab ')).toBe(false);
    expect(noteOk('Away')).toBe(true);
  });
});
