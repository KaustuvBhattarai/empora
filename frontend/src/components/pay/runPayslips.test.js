import { describe, expect, it } from 'vitest';
import { mailParams, mailStateText, mailStateTone, sendText } from './runPayslips';

describe('payslip e-mail helpers', () => {
  it('labels the states with counts', () => {
    const counts = { sent: 3, not_sent: 2, failed: 1 };
    expect(mailStateText('all', counts)).toBe('All · 6');
    expect(mailStateText('not_sent', counts)).toBe('Not sent · 2');
    expect(mailStateText('failed')).toBe('Failed');
    expect(mailStateTone('sent')).toBe('success');
    expect(mailStateTone('not_sent')).toBe('neutral');
  });

  it('builds the query and the toast', () => {
    expect(mailParams({ branchId: 'b', orgUnitId: null }, 'sent')).toEqual({ branchId: 'b', state: 'sent' });
    expect(mailParams({}, 'all')).toEqual({});
    expect(sendText({ sent: 1, notSent: 0 })).toBe('1 payslip e-mailed.');
    expect(sendText({ sent: 4, notSent: 2 })).toBe('4 payslips e-mailed; 2 without an e-mail address not sent.');
  });
});
