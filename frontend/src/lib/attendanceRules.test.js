import { describe, expect, it } from 'vitest';
import {
  breakdownText,
  channelsOff,
  cleanOtRule,
  emptyRule,
  graceSummary,
  lineStatus,
  minutes,
  onOff,
  otRuleText,
  policyOptions,
  RULE_TABS,
  slabRanges,
  sortSlabs,
  switchesOn,
} from './attendanceRules';

describe('attendance rules (AT-10)', () => {
  it("keeps Rigo's tabs in order", () => {
    expect(RULE_TABS.map((t) => t.value)).toEqual([
      'all',
      'web',
      'mobile',
      'field',
      'noLateEmail',
      'skipInReport',
      'geofence',
      'noAbsentDeduction',
      'skipPenalty',
    ]);
  });
  it('reads a channel nobody set as allowed by the company', () => {
    const r = emptyRule();
    expect(onOff(r, 'webClockIn')).toBe('On (company)');
    expect(onOff({ ...r, webClockIn: false }, 'webClockIn')).toBe('Off');
    expect(onOff(r, 'skipLatePenalty')).toBe('Off');
    expect(onOff({ ...r, skipLatePenalty: true }, 'skipLatePenalty')).toBe('On');
  });
  it('summarises the switches, channels and own grace', () => {
    const r = { ...emptyRule(), webClockIn: false, skipLatePenalty: true, skipInReports: true, dayGraceInMin: 30 };
    expect(switchesOn(r)).toEqual(['Skip in att report', 'Skip penalty']);
    expect(channelsOff(r)).toEqual(['Web check in']);
    expect(graceSummary(r)).toBe('30 in, – out a day');
    expect(graceSummary({ ...r, monthGraceInMin: 90, monthGraceOutMin: 45 })).toBe('30 in, – out a day; 90 in, 45 out a month');
    expect(graceSummary(emptyRule())).toBe('');
  });
});

describe('late penalty (AT-3)', () => {
  it("offers Rigo's two policies, and the count rule only where it is saved", () => {
    expect(policyOptions('cutoff').map((o) => o.value)).toEqual(['cutoff', 'progressive']);
    expect(policyOptions('count').map((o) => o.value)).toEqual(['cutoff', 'progressive', 'count']);
    expect(policyOptions('cutoff')[0].label).toBe('Direct cut-off penalty policy');
  });
  it("words a line's status as Rigo does", () => {
    expect(lineStatus({ status: 'not_sent', penaltyDays: 0.5 })).toEqual({ tone: 'warning', label: 'Not sent' });
    expect(lineStatus({ status: 'not_sent', penaltyDays: 0 }).label).toBe('No penalty');
    expect(lineStatus({ status: 'sent', penaltyDays: 0 }).label).toBe('Sent');
    expect(lineStatus({ status: 'reversed', penaltyDays: 1 }).label).toBe('Reversed');
  });
  it('explains what made the penalty', () => {
    expect(breakdownText('cutoff', { irregularDays: 4, veryLateCheckIns: 1, incomplete: 2 })).toBe(
      '4 irregular days, 1 after the cut-off in, 2 without check-out',
    );
    expect(breakdownText('cutoff', { irregularDays: 1 })).toBe('1 irregular day');
    expect(breakdownText('progressive', { lateDays: 3, earlyDays: 0 })).toBe('3 late');
    expect(breakdownText('cutoff', null)).toBe('');
  });
  it('shows minutes and slabs plainly', () => {
    expect(minutes(40)).toBe('40 min');
    expect(minutes(65)).toBe('1 h 05 min');
    expect(minutes(0)).toBe('');
    const hku = [4, 5, 6, 7, 8, 9, 10].map((count) => ({ count, days: 0.5 }));
    expect(slabRanges(hku)).toEqual(['4–10 irregular days: 0.5 days']);
    expect(slabRanges([...hku, { count: 12, days: 1 }])).toEqual(['4–10 irregular days: 0.5 days', '12 irregular days: 1 day']);
    expect(sortSlabs([{ overMin: 90 }, { overMin: 45 }, { overMin: 45 }], 'overMin')).toEqual([{ overMin: 45 }, { overMin: 90 }]);
  });
});

describe('Auto OT Rule (AT-23)', () => {
  it('keeps only the values set, and nothing set is the company rule', () => {
    expect(cleanOtRule({ otMinThresholdMin: 60, otRoundingMin: '', multiplier: null })).toEqual({ otMinThresholdMin: 60 });
    expect(cleanOtRule({ otCapDayMin: '' })).toBeNull();
    expect(cleanOtRule(null)).toBeNull();
    expect(emptyRule().otPolicy).toBeNull();
  });
  it('reads as one line', () => {
    expect(otRuleText({ otMinThresholdMin: 60, otRoundingMin: 15, multiplier: 2 })).toBe('After 60 min, round to 15 min, × 2');
    expect(otRuleText({ otCapDayMin: 120 })).toBe('At most 120 min a day');
    expect(otRuleText(null)).toBe('');
  });
});
