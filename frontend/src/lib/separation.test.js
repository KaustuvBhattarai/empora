import { describe, expect, it } from 'vitest';
import { flagChanges, payStatus, settlementStatus } from './separation';

describe('separation flags', () => {
  it("uses RigoHR's words for the Pay and Settlement columns", () => {
    expect(payStatus({ do_not_process_pay: false })).toEqual({ tone: 'success', label: 'Process pay' });
    expect(payStatus({ do_not_process_pay: true })).toEqual({ tone: 'warning', label: 'Do not process pay' });
    expect(settlementStatus({ without_settlement: false }).label).toBe('Yes');
    expect(settlementStatus({ without_settlement: true }).label).toBe('Record only');
  });

  it('sends only what changed', () => {
    const row = { do_not_process_pay: false, without_settlement: true, flags_note: 'Absconded' };
    expect(flagChanges(row, { doNotProcessPay: false, withoutSettlement: true, flagsNote: 'Absconded' })).toEqual({});
    expect(flagChanges(row, { doNotProcessPay: true, withoutSettlement: true, flagsNote: 'Absconded' })).toEqual({ doNotProcessPay: true });
    expect(flagChanges(row, { doNotProcessPay: false, withoutSettlement: false, flagsNote: '  ' })).toEqual({
      withoutSettlement: false,
      flagsNote: null,
    });
  });
});
