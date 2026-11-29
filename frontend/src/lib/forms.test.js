import { describe, expect, it } from 'vitest';
import { plainLabel, problemsOf, serverProblems, summaryText } from './formFeedback';
import { anyDirty, leaving, markClean, markDirty, snapshot, unsavedMessage } from './unsaved';

describe('form feedback (UX-005)', () => {
  it('keeps only the checks that failed, as sentences', () => {
    expect(problemsOf({ reason: 'say why', typeId: null, to: '' })).toEqual({ reason: 'Say why.' });
    expect(problemsOf(undefined)).toEqual({});
  });

  it('takes field errors from a validation answer, and leaves other answers to the form', () => {
    const validation = {
      status: 400,
      issues: [
        { path: 'reason', message: 'required' },
        { path: ['items', 0, 'amount'], message: 'too big' },
      ],
    };
    expect(serverProblems(validation)).toEqual({ reason: 'Required.', 'items.0.amount': 'Too big.' });
    expect(serverProblems({ status: 409, message: 'These dates overlap another request' })).toBeNull();
  });

  it('reads a label without its required mark', () => {
    expect(plainLabel('Leave type *')).toBe('Leave type');
    expect(plainLabel('  Reason\n *')).toBe('Reason');
    expect(plainLabel(null)).toBe('');
  });

  it('says how many fields need attention, and which', () => {
    expect(summaryText(['Leave type', 'Reason'])).toBe('2 fields need attention: Leave type, Reason.');
    expect(summaryText(['Reason'])).toBe('1 field needs attention: Reason.');
    expect(summaryText(['', ''])).toBe('1 field needs attention.');
  });
});

describe('unsaved changes (UX-014)', () => {
  const at = (pathname) => ({ pathname, search: '', hash: '' });

  it('asks before leaving a page while a form is dirty, and only then', () => {
    expect(leaving(at('/employees/1'), at('/payroll'))).toBe(false);
    const before = snapshot();
    markDirty('a', 'The employee details you entered have not been saved.');
    expect(snapshot()).toBeGreaterThan(before);
    expect(anyDirty()).toBe(true);
    expect(leaving(at('/employees/1'), at('/payroll'))).toBe(true);
    markClean('a');
    expect(anyDirty()).toBe(false);
    expect(leaving(at('/employees/1'), at('/payroll'))).toBe(false);
  });

  it('lets filters change and the sign-out through', () => {
    markDirty('b', 'x');
    expect(leaving(at('/leave/history'), { pathname: '/leave/history', search: '?stage=pending', hash: '' })).toBe(false);
    expect(leaving(at('/leave/history'), at('/login'))).toBe(false);
    markClean('b');
  });

  it('says what the form in front has not saved', () => {
    markDirty('page', 'Your changes to payroll settings have not been saved.');
    markDirty('drawer', 'Your leave request has not been sent.');
    expect(unsavedMessage()).toBe('Your leave request has not been sent.');
    markClean('drawer');
    expect(unsavedMessage()).toBe('Your changes to payroll settings have not been saved.');
    markClean('page');
    expect(unsavedMessage()).toBe('');
  });
});
