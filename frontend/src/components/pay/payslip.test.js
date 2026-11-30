import { describe, expect, it } from 'vitest';
import {
  trimmed,
  fiscalYearOf,
  followOffset,
  fyLabel,
  groupLines,
  hasPaisa,
  moneyParts,
  moneyText,
  neighbour,
  paidDaysText,
  payslipStatus,
  runTypeLabel,
  splitShares,
  stepIndex,
  sumOf,
  swipeStep,
  taxSpread,
  yearTotals,
} from './payslip';

const line = (code, type, amount) => ({ code, type, amount, name_en: code });

describe('the lines of a statement', () => {
  const lines = [
    line('BASIC', 'earning', '56550.00'),
    line('OT', 'earning', '0.00'),
    line('SSF_EE', 'deduction', '6221.00'),
    line('TDS', 'deduction', '3120.00'),
    line('SSF_ER', 'employer_contribution', '11310.00'),
    line('GROSS', 'statistical', '56550.00'),
  ];

  it('groups earnings, deductions and the employer’s contributions, without zero or statistical lines', () => {
    const g = groupLines(lines);
    expect(g.earnings.map((l) => l.code)).toEqual(['BASIC']);
    expect(g.deductions.map((l) => l.code)).toEqual(['SSF_EE', 'TDS']);
    expect(g.employer.map((l) => l.code)).toEqual(['SSF_ER']);
    expect(g.noncash).toEqual([]);
  });

  it('copes with no lines at all', () => {
    expect(groupLines(undefined)).toEqual({ earnings: [], deductions: [], employer: [], noncash: [] });
  });

  it('adds decimal strings without floating-point dust', () => {
    expect(sumOf([{ amount: '0.10' }, { amount: '0.20' }])).toBe(0.3);
    expect(sumOf(groupLines(lines).deductions)).toBe(9341);
    expect(sumOf([{ net: '100.50' }, { net: null }], 'net')).toBe(100.5);
  });
});

describe('a payslip’s run and status', () => {
  it('names extra runs and leaves the regular run unnamed', () => {
    expect(runTypeLabel('regular')).toBeNull();
    expect(runTypeLabel(undefined)).toBeNull();
    expect(runTypeLabel('arrears')).toBe('Arrears run');
    expect(runTypeLabel('final_settlement')).toBe('Final settlement run');
    expect(runTypeLabel('off_cycle', 'Dashain Bonus')).toBe('Dashain Bonus');
  });

  it('says published, not published, draft or on hold', () => {
    expect(payslipStatus({ published_at: '2026-11-18T05:00:00Z' })).toEqual({ tone: 'success', label: 'Published' });
    expect(payslipStatus({ locked_at: '2026-11-17T05:00:00Z' })).toEqual({ tone: 'info', label: 'Locked, not published' });
    expect(payslipStatus({})).toEqual({ tone: 'neutral', label: 'Draft' });
    expect(payslipStatus({ published_at: 'x', held: { status: 'held' } })).toEqual({ tone: 'warning', label: 'On hold' });
    expect(payslipStatus({ published_at: 'x', held: { status: 'releasing' } }).label).toBe('Being released');
  });
});

describe('the earnings-versus-deductions bar', () => {
  it('splits the bar by the two amounts', () => {
    expect(splitShares(75, 25)).toEqual({ earnings: 75, deductions: 25 });
    expect(splitShares('77330.00', '9341.00').earnings).toBeCloseTo(89.22, 1);
  });

  it('keeps a small share visible and draws nothing for nothing', () => {
    expect(splitShares(10000, 1).deductions).toBe(2);
    expect(splitShares(1, 10000).deductions).toBe(98);
    expect(splitShares(5000, 0)).toEqual({ earnings: 100, deductions: 0 });
    expect(splitShares(0, 300)).toEqual({ earnings: 0, deductions: 100 });
    expect(splitShares(0, 0)).toBeNull();
    expect(splitShares(null, undefined)).toBeNull();
  });
});

describe('money as a headline figure', () => {
  it('shows paisa only when there are any', () => {
    expect(hasPaisa('67989.00')).toBe(false);
    expect(hasPaisa('67989.50')).toBe(true);
    expect(moneyParts('67989.00')).toEqual({ sign: '', currency: 'NPR', whole: '67,989', fraction: '' });
    expect(moneyParts('67989.5')).toEqual({ sign: '', currency: 'NPR', whole: '67,989', fraction: '.50' });
  });

  it('groups digits in lakhs and crores, and keeps a fixed number of decimals while counting', () => {
    expect(moneyParts(117017).whole).toBe('1,17,017');
    expect(moneyParts(12345678.9, 2)).toEqual({ sign: '', currency: 'NPR', whole: '1,23,45,678', fraction: '.90' });
    expect(moneyParts(4321.4, 0).whole).toBe('4,321');
  });

  it('writes the sign before the currency, as fmtMoney does', () => {
    expect(moneyText(-1500)).toBe('−NPR 1,500');
    expect(moneyText(-0.001, 0)).toBe('NPR 0');
    expect(moneyText('3555.00')).toBe('NPR 3,555');
  });
});

describe('a year of payslips', () => {
  it('totals net, gross and tax', () => {
    const rows = [
      { net: '67989.00', gross: '77330.00', tds: '3120.00' },
      { net: '3555.00', gross: '4500.00', tds: '450.00' },
    ];
    expect(yearTotals(rows)).toEqual({ net: 71544, gross: 81830, tds: 3570, count: 2 });
    expect(yearTotals([])).toEqual({ net: 0, gross: 0, tds: 0, count: 0 });
  });

  it('starts the fiscal year in Shrawan', () => {
    expect(fiscalYearOf(2083, 4)).toBe(2083);
    expect(fiscalYearOf(2084, 3)).toBe(2083);
    expect(fyLabel(2083)).toBe('FY 2083/84');
    expect(fyLabel(2099)).toBe('FY 2099/00');
  });

  it('writes days with decimals only when there are any', () => {
    expect(trimmed('29.00')).toBe('29');
    expect(trimmed('29.50')).toBe('29.5');
    expect(paidDaysText('29.00', '1.00')).toBe('29 paid days, 1 unpaid');
    expect(paidDaysText('1', '0')).toBe('1 paid day');
  });
});

describe('moving between months', () => {
  it('steps within the payslips there are', () => {
    expect(stepIndex(0, -1, 5)).toBe(0);
    expect(stepIndex(0, 1, 5)).toBe(1);
    expect(stepIndex(4, 1, 5)).toBe(4);
    expect(stepIndex(3, 1, 0)).toBe(0);
    expect(neighbour(0, -1, 5)).toBeNull();
    expect(neighbour(0, 1, 5)).toBe(1);
    expect(neighbour(4, 1, 5)).toBeNull();
  });

  it('follows the finger while there is a month that way, and resists past the end', () => {
    const open = { canEarlier: true, canLater: true, width: 340 };
    expect(followOffset(60, open)).toBe(60);
    expect(followOffset(-60, open)).toBe(-60);
    // Past 60% of the card it slows down.
    expect(followOffset(300, open)).toBeLessThan(300);
    expect(followOffset(300, open)).toBeGreaterThan(204);
    const end = { canEarlier: true, canLater: false, width: 340 };
    const pulled = followOffset(-200, end);
    expect(pulled).toBeLessThan(0);
    expect(Math.abs(pulled)).toBeLessThanOrEqual(51);
  });

  it('turns a swipe into a step: far enough or a quick flick', () => {
    // Right brings the earlier month (+1), left the later one (−1).
    expect(swipeStep({ dx: 120, dt: 400, width: 340 })).toBe(1);
    expect(swipeStep({ dx: -120, dt: 400, width: 340 })).toBe(-1);
    expect(swipeStep({ dx: 30, dt: 400, width: 340 })).toBe(0);
    expect(swipeStep({ dx: -40, dt: 60, width: 340 })).toBe(-1);
    expect(swipeStep({ dx: 0, dt: 10, width: 340 })).toBe(0);
    expect(swipeStep({ dx: 20, dt: 10, width: 340 })).toBe(0);
  });
});

describe('the tax of one payslip in plain words', () => {
  const tax = { annualTax: '40176.00', ytdTdsPaid: '12093.00', remainingMonths: 9, tdsThisMonth: '3120.00' };

  it('explains an even spread over the months left', () => {
    expect(taxSpread(tax, '3120.00')).toEqual({ annual: 40176, before: 12093, due: 28083, months: 9 });
  });

  it('says nothing when the deduction was not the even spread or the figures are missing', () => {
    expect(taxSpread(tax, '28083.00')).toBeNull();
    expect(taxSpread(null, '3120.00')).toBeNull();
    expect(taxSpread({ annualTax: '1' }, '3120.00')).toBeNull();
    expect(taxSpread({ ...tax, remainingMonths: 0 }, '3120.00')).toBeNull();
  });
});
