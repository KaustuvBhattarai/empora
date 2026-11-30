import { describe, expect, it } from 'vitest';
import { payslipsText, periodRefusal, runStateText, runStateTone } from './payRuns';

describe('pay run states in Rigo words', () => {
  it('shows the saved count only while the run is open', () => {
    expect(runStateText({ state: 'open', label: 'Open', saved: 206, total: 214 })).toBe('Open, 206 / 214 saved');
    expect(runStateText({ state: 'open', label: 'Open', saved: 0 })).toBe('Open');
    expect(runStateText({ state: 'open', label: 'Open', saved: 3 })).toBe('Open, 3 saved');
    expect(runStateText({ state: 'closed', label: 'Closed', saved: 214, total: 214 })).toBe('Closed');
    expect(runStateText(null)).toBe('—');
  });

  it('gives each state a tone', () => {
    expect(runStateTone({ state: 'open' })).toBe('warning');
    expect(runStateTone({ state: 'closed' })).toBe('success');
    expect(runStateTone(undefined)).toBe('neutral');
  });

  it('says whether a closed run has published payslips', () => {
    expect(payslipsText({ state: 'closed', payslips: 'published' })).toBe('Published');
    expect(payslipsText({ state: 'closed', payslips: 'not_published' })).toBe('Not published');
    expect(payslipsText({ state: 'open' })).toBeNull();
  });

  it('reads a refusal of a month out of order', () => {
    const e = { message: 'Kartik 2083 is still open', details: { code: 'earlier_period_open', bsYear: 2083, bsMonth: 7, runId: 'r1' } };
    expect(periodRefusal(e)).toEqual({
      code: 'earlier_period_open',
      message: 'Kartik 2083 is still open',
      bsYear: 2083,
      bsMonth: 7,
      runId: 'r1',
    });
    expect(periodRefusal({ message: 'x', details: { code: 'other' } })).toBeNull();
    expect(periodRefusal(null)).toBeNull();
  });
});
