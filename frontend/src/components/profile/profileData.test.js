import { describe, expect, it } from 'vitest';
import { servicePeriodText } from './profileData';
import {
  attendanceSummary,
  buildCareer,
  groupByYear,
  leaveTaken,
  monthOf,
  ringOf,
  ringWorthy,
  serviceSpan,
  tenure,
  tenureParts,
  tenureWords,
  yearOf,
} from './profileData';

const TODAY = '2026-11-29'; // 13 Mangsir 2083

describe('tenure', () => {
  it('counts whole years and months in the Nepali calendar', () => {
    // 2 Baishakh 2081 to 13 Mangsir 2083.
    expect(tenure('2024-04-14', TODAY)).toMatchObject({ years: 2, months: 7 });
    // 1 Baishakh 2083 is the day before the anniversary in the Nepali calendar, though 14 April in both years.
    expect(tenure('2024-04-14', '2026-04-14')).toMatchObject({ years: 1, months: 11 });
    expect(tenure('2024-04-14', '2026-04-15')).toMatchObject({ years: 2, months: 0 });
  });

  it('falls back to the Gregorian calendar outside the Nepali table, and refuses nonsense', () => {
    expect(tenure('1900-01-15', '1901-03-14')).toMatchObject({ years: 1, months: 1 });
    expect(tenure(null, TODAY)).toBeNull();
    expect(tenure('2026-12-01', TODAY)).toBeNull();
    expect(tenure('not a date', TODAY)).toBeNull();
  });

  it('counts days under a month', () => {
    expect(tenure('2026-11-17', TODAY)).toEqual({ years: 0, months: 0, days: 12 });
    expect(tenure(TODAY, TODAY)).toEqual({ years: 0, months: 0, days: 0 });
  });
});

describe('tenure in words and parts', () => {
  it('reads naturally', () => {
    expect(tenureWords({ years: 3, months: 2, days: 1160 })).toBe('3 years 2 months');
    expect(tenureWords({ years: 1, months: 0, days: 370 })).toBe('1 year');
    expect(tenureWords({ years: 0, months: 1, days: 31 })).toBe('1 month');
    expect(tenureWords({ years: 0, months: 0, days: 1 })).toBe('1 day');
    expect(tenureWords(null)).toBeNull();
  });

  it('splits figures from units for a large figure', () => {
    expect(tenureParts({ years: 2, months: 7, days: 959 })).toEqual([
      { value: 2, unit: 'years' },
      { value: 7, unit: 'months' },
    ]);
    expect(tenureParts({ years: 1, months: 0, days: 365 })).toEqual([{ value: 1, unit: 'year' }]);
    expect(tenureParts({ years: 0, months: 0, days: 12 })).toEqual([{ value: 12, unit: 'days' }]);
    expect(tenureParts(null)).toEqual([]);
  });
});

describe('serviceSpan', () => {
  it('serves from the join date to today', () => {
    expect(serviceSpan({ join_date: '2024-04-14', status: 'active' }, TODAY)).toMatchObject({
      phase: 'serving',
      tenure: { years: 2, months: 7 },
    });
  });

  it('stops at the exit date once the person has left, and waits before the join date', () => {
    const left = serviceSpan({ join_date: '2024-04-14', exit_date: '2025-04-14', status: 'exited' }, TODAY);
    expect(left).toMatchObject({ phase: 'left', exit: '2025-04-14', tenure: { years: 0, months: 11 } });
    expect(serviceSpan({ join_date: '2026-12-15', status: 'active' }, TODAY)).toMatchObject({ phase: 'future', tenure: null });
    // A last working day still ahead: still serving.
    expect(serviceSpan({ join_date: '2024-04-14', exit_date: '2026-12-15', status: 'active' }, TODAY).phase).toBe('serving');
  });
});

describe('buildCareer', () => {
  const emp = { join_date: '2024-04-14', probation_end: null, exit_date: null, status: 'active' };

  it('shows only the join date when that is all the record holds', () => {
    const steps = buildCareer({ events: [], assignments: [], employee: emp, today: TODAY });
    expect(steps).toHaveLength(1);
    expect(steps[0]).toMatchObject({ kind: 'hire', label: 'Joined', date: '2024-04-14', state: 'done', current: true });
  });

  it('uses the recorded hire event instead of the join date, newest first', () => {
    const events = [
      {
        id: 'p',
        kind: 'promotion',
        label: 'Promoted',
        effectiveDate: '2025-07-17',
        status: 'applied',
        summary: 'Lead, grade 5',
        createdBy: 'Sneha',
      },
      { id: 'h', kind: 'hire', label: 'Joined', effectiveDate: '2024-04-14', status: 'applied', summary: 'Engineer' },
    ];
    const steps = buildCareer({ events, assignments: [], employee: emp, today: TODAY });
    expect(steps.map((s) => s.key)).toEqual(['event-p', 'event-h']);
    expect(steps[0]).toMatchObject({ summary: 'Lead, grade 5', by: 'Sneha', current: true, eventId: 'p' });
    expect(steps[1].current).toBe(false);
  });

  it('puts what is scheduled or ahead above what has happened', () => {
    const events = [{ id: 's', kind: 'transfer', label: 'Transferred', effectiveDate: '2026-12-15', status: 'scheduled' }];
    const steps = buildCareer({ events, assignments: [], employee: { ...emp, probation_end: '2027-01-14' }, today: TODAY });
    expect(steps.map((s) => [s.label, s.state])).toEqual([
      ['Probation ends', 'upcoming'],
      ['Transferred', 'scheduled'],
      ['Joined', 'done'],
    ]);
    expect(steps.find((s) => s.current).label).toBe('Joined');
  });

  it('leaves the probation out once a confirmation is recorded', () => {
    const events = [{ id: 'c', kind: 'confirmation', label: 'Confirmed', effectiveDate: '2024-10-14', status: 'applied' }];
    const steps = buildCareer({ events, assignments: [], employee: { ...emp, probation_end: '2024-10-14' }, today: TODAY });
    expect(steps.map((s) => s.label)).toEqual(['Confirmed', 'Joined']);
  });

  it('shows an exit date while no separation is recorded, and not twice once it is', () => {
    const leaving = buildCareer({ events: [], assignments: [], employee: { ...emp, exit_date: '2026-12-15' }, today: TODAY });
    expect(leaving[0]).toMatchObject({ label: 'Last working day', state: 'upcoming' });
    const left = buildCareer({
      events: [{ id: 'x', kind: 'separation', label: 'Left the company', effectiveDate: '2026-11-01', status: 'applied' }],
      assignments: [],
      employee: { ...emp, exit_date: '2026-11-01', status: 'exited' },
      today: TODAY,
    });
    expect(left.map((s) => s.label)).toEqual(['Left the company', 'Joined']);
  });

  it('tells a change in the assignment history that no career event covers, and nothing else', () => {
    const assignments = [
      {
        valid_from: '2024-04-14',
        branch_id: 'k',
        branch_name: 'Kathmandu',
        org_unit_id: 'e',
        org_unit_name: 'Engineering',
        manager_id: 'm1',
        manager_name: 'Aarav',
        employment_type: 'regular',
      },
      {
        valid_from: '2025-01-01',
        branch_id: 'p',
        branch_name: 'Pokhara',
        org_unit_id: 'e',
        org_unit_name: 'Engineering',
        manager_id: 'm1',
        manager_name: 'Aarav',
        employment_type: 'regular',
      },
      // The day of a recorded event: the event tells it.
      {
        valid_from: '2025-07-17',
        branch_id: 'p',
        branch_name: 'Pokhara',
        org_unit_id: 'e',
        org_unit_name: 'Engineering',
        manager_id: 'm2',
        manager_name: 'Sita',
        employment_type: 'regular',
      },
      // Nothing a person would see changed (a carried workforce column, a probation end).
      {
        valid_from: '2026-01-01',
        branch_id: 'p',
        branch_name: 'Pokhara',
        org_unit_id: 'e',
        org_unit_name: 'Engineering',
        manager_id: 'm2',
        manager_name: 'Sita',
        employment_type: 'regular',
      },
      {
        valid_from: '2026-03-01',
        branch_id: 'p',
        branch_name: 'Pokhara',
        org_unit_id: 'e',
        org_unit_name: 'Engineering',
        manager_id: 'm3',
        manager_name: 'Hari',
        employment_type: 'regular',
      },
    ];
    const events = [
      {
        id: 'm',
        kind: 'manager_change',
        label: 'Manager changed',
        effectiveDate: '2025-07-17',
        status: 'applied',
        summary: 'Reports to Sita',
      },
    ];
    const steps = buildCareer({ events, assignments, employee: emp, today: TODAY });
    expect(steps.map((s) => [s.date, s.label, s.summary])).toEqual([
      ['2026-03-01', 'Manager changed', 'Reports to Hari'],
      ['2025-07-17', 'Manager changed', 'Reports to Sita'],
      ['2025-01-01', 'Transferred', 'Pokhara branch'],
      ['2024-04-14', 'Joined', null],
    ]);
  });

  it('does not read the first assignment period, or one before the join date, as a change', () => {
    const assignments = [
      { valid_from: '2023-01-01', branch_id: 'a', branch_name: 'A' },
      { valid_from: '2024-01-01', branch_id: 'b', branch_name: 'B' },
    ];
    expect(buildCareer({ events: [], assignments, employee: emp, today: TODAY }).map((s) => s.label)).toEqual(['Joined']);
  });

  it('has nothing to say without a record', () => {
    expect(buildCareer({ events: null, assignments: null, employee: null, today: TODAY })).toEqual([]);
  });
});

describe('groupByYear', () => {
  it('groups consecutive steps by their Nepali year', () => {
    const groups = groupByYear([{ date: '2026-11-01' }, { date: '2026-05-01' }, { date: '2026-04-01' }, { date: '2024-04-14' }]);
    expect(groups.map((g) => [g.year, g.steps.length])).toEqual([
      ['2083', 2],
      ['2082', 1],
      ['2081', 1],
    ]);
    expect(yearOf('1900-01-01')).toBe('1900');
  });
});

describe('ringOf', () => {
  it('reads an accruing balance against what was credited this year', () => {
    const r = ringOf({ opening: 1, accrued: 5, carried: 0, compOff: 0, adjustments: 0, taken: 2, cancelled: 0, available: 3, pending: 1 });
    expect(r).toMatchObject({ available: 3, pending: 1, whole: 6, taken: 2, perEvent: false });
  });

  it('shows no fraction for leave granted per event', () => {
    const r = ringOf({
      opening: 0,
      accrued: 0,
      available: 15,
      pending: 0,
      explanation: 'Up to 15 paid day(s) per event (statutory); 0.00 day(s) taken this fiscal year',
    });
    expect(r).toMatchObject({ available: 15, whole: null, perEvent: true });
  });

  it('shows no fraction when nothing was credited', () => {
    expect(ringOf({ available: 0, pending: 0 })).toMatchObject({ available: 0, whole: null });
    expect(ringOf(null)).toMatchObject({ available: 0, whole: null });
  });
});

describe('ringWorthy and leaveTaken', () => {
  const balances = [
    { code: 'SICK', paid: true, available: 4, taken: 0, pending: 0, fiscalYear: '2083/84' },
    { code: 'LWP', paid: false, available: 0, taken: 0, pending: 0, fiscalYear: '2083/84' },
    { code: 'SPECIAL', paid: false, available: 0, taken: 1.5, cancelled: 0.5, pending: 0, fiscalYear: '2083/84' },
    { code: 'CASUAL', paid: true, available: 4, taken: 2, cancelled: 0, pending: 0, fiscalYear: '2083/84' },
  ];

  it('keeps paid leave and unpaid leave that was used', () => {
    expect(ringWorthy(balances).map((b) => b.code)).toEqual(['SICK', 'SPECIAL', 'CASUAL']);
  });

  it('adds up leave taken net of cancellations', () => {
    expect(leaveTaken(balances)).toEqual({ days: 3, fiscalYear: '2083/84' });
    expect(leaveTaken([])).toEqual({ days: 0, fiscalYear: null });
  });
});

describe('monthOf', () => {
  it('finds the Nepali month of a date', () => {
    expect(monthOf(TODAY)).toEqual({ startAd: '2026-11-17', endAd: '2026-12-15', days: 29, name: 'Mangsir', year: 2083 });
    expect(monthOf('1800-01-01')).toBeNull();
    expect(monthOf(null)).toBeNull();
  });
});

describe('attendanceSummary', () => {
  it('rates working days before today, as the HR overview does, and counts a late arrival today', () => {
    const days = [
      { local_date: '2026-11-17', status: 'Present', late_min: 0 },
      { local_date: '2026-11-18', status: 'Present', late_min: 12 },
      { local_date: '2026-11-19', status: 'Absent', late_min: 0 },
      { local_date: '2026-11-20', status: 'HalfDay', late_min: 0 },
      { local_date: '2026-11-21', status: 'WeeklyOff', late_min: 0 },
      { local_date: '2026-11-22', status: 'OnLeave', late_min: 0 },
      { local_date: '2026-11-23', status: 'Incomplete', late_min: 5 },
      { local_date: TODAY, status: 'Incomplete', late_min: 30 },
      { local_date: '2026-12-01', status: 'Absent', late_min: 9 },
    ];
    const s = attendanceSummary(days, TODAY);
    expect(s).toMatchObject({ working: 6, present: 3, late: 3 });
    expect(s.rate).toBeCloseTo(50);
  });

  it('has no rate before the first working day', () => {
    expect(attendanceSummary([{ local_date: TODAY, status: 'Present' }], TODAY)).toMatchObject({ working: 0, rate: null });
    expect(attendanceSummary(null, TODAY).rate).toBeNull();
  });
});

describe('service period (CH-5)', () => {
  it('writes years, months and days, leaving out the ones at zero', () => {
    expect(servicePeriodText({ years: 7, months: 10, days: 10 })).toBe('7 years 10 months 10 days');
    expect(servicePeriodText({ years: 1, months: 0, days: 1 })).toBe('1 year 1 day');
    expect(servicePeriodText({ years: 0, months: 0, days: 0 })).toBe('Joined today');
    expect(servicePeriodText(null)).toBeNull();
  });
});
