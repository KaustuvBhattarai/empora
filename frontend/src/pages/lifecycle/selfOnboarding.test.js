import { describe, expect, it } from 'vitest';
import { askSummary, leftToDo, ONBOARDING_STATUS, remindable, waitingFor, waivable } from './selfOnboarding';

describe("HR's self-onboarding list", () => {
  it('says what is left, or what waits for HR', () => {
    expect(leftToDo({ status: 'pending', missing: ['PAN', 'Passport-size photo'], waitingForHr: [] })).toBe('PAN, Passport-size photo');
    expect(leftToDo({ status: 'submitted', missing: [], waitingForHr: ['Citizenship certificate'] })).toBe(
      'For HR to check: Citizenship certificate',
    );
    expect(leftToDo({ status: 'pending', missing: [], waitingForHr: [] })).toBe('Everything filled in; not yet submitted');
    expect(leftToDo({ status: 'waived', waiveReason: 'Short contract' })).toBe('Waived: Short contract');
  });

  it('shows status as a dot and a word, never a coloured pill', () => {
    expect(Object.values(ONBOARDING_STATUS).every((s) => s.tone && s.label)).toBe(true);
    expect(ONBOARDING_STATUS.pending.label).toBe('Waiting for the employee');
  });

  it('counts the days waited', () => {
    expect(waitingFor(null)).toBe('—');
    expect(waitingFor(0)).toBe('Today');
    expect(waitingFor(1)).toBe('1 day');
    expect(waitingFor(12)).toBe('12 days');
  });

  it('reminds and waives only what the employee still has to do', () => {
    const row = {
      status: 'pending',
      items: [
        { key: 'pan', state: 'missing' },
        { key: 'dob', state: 'draft' },
        { key: 'photo', state: 'waiting' },
      ],
    };
    expect(waivable(row).map((i) => i.key)).toEqual(['pan']);
    expect(remindable(row)).toBe(true);
    expect(remindable({ ...row, status: 'submitted' })).toBe(false);
  });

  it('says what asking did', () => {
    expect(askSummary({ asked: 2, alreadyOpen: 1, complete: 0, noAccount: 0 })).toBe(
      'Asked 2 people; they see it at their next sign-in. Not asked: 1 already onboarding.',
    );
    expect(askSummary({ asked: 1, alreadyOpen: 0, complete: 0, noAccount: 1 })).toBe(
      'Asked 1 person; they see it at their next sign-in. 1 person without a sign-in account yet will see it when they get one.',
    );
    expect(askSummary({ asked: 0, alreadyOpen: 0, complete: 3, noAccount: 0 })).toBe(
      'Nobody was asked. Not asked: 3 with nothing missing.',
    );
  });
});
