import { describe, expect, it } from 'vitest';
import {
  createdText,
  defaultMethod,
  distinctOptions,
  filterCandidates,
  invitedText,
  inviteMethods,
  receivesMail,
  statusChips,
  userQuery,
} from './accounts';

describe('the Users page filters', () => {
  it('shows each status with the count the server gave', () => {
    expect(statusChips({ active: 237, pending: 12, disabled: 246 }).map((c) => [c.label, c.count])).toEqual([
      ['Active', 237],
      ['Pending', 12],
      ['Disabled', 246],
    ]);
    expect(statusChips(undefined).every((c) => c.count === 0)).toBe(true);
  });
  it('sends only the filters that are set', () => {
    expect(userQuery({ status: 'all', q: '  ', branchId: null })).toEqual({});
    expect(userQuery({ status: 'pending', q: ' W001 ', branchId: 'b1', role: 'hr' })).toEqual({
      status: 'pending',
      q: 'W001',
      branchId: 'b1',
      role: 'hr',
    });
  });
});

describe('how an invitation can go', () => {
  const asha = { name: 'Asha', email: 'asha@plantco.com.np', employee_id: 'e1' };
  const bikash = { name: 'Bikash', email: 'w002.plant@staff.invalid', employee_id: 'e2' };
  const office = { name: 'Office', email: 'office@plantco.com.np', employee_id: null };
  it('knows the logins that never receive mail', () => {
    expect(receivesMail('asha@plantco.com.np')).toBe(true);
    for (const x of ['w002.plant@staff.invalid', 'x@example.com', 'x@site.test', '', null]) expect(receivesMail(x)).toBe(false);
  });
  it('e-mails only with mail set up and a real address for everyone', () => {
    expect(inviteMethods([asha], true).find((m) => m.value === 'email').disabled).toBe(false);
    expect(inviteMethods([asha], false).find((m) => m.value === 'email').why).toMatch(/not set up/);
    expect(inviteMethods([asha, bikash], true).find((m) => m.value === 'email').why).toMatch(/Bikash has no login/);
    expect(defaultMethod([asha], true)).toBe('email');
    expect(defaultMethod([asha, bikash], true)).toBe('phone');
  });
  it('gives a PIN only to people with an employee record', () => {
    expect(inviteMethods([office], true).find((m) => m.value === 'phone').disabled).toBe(true);
  });
});

describe('the words after creating and inviting', () => {
  it('says nobody is invited yet', () => {
    expect(createdText({ created: [1, 2], skipped: [] })).toBe(
      '2 accounts created. They are pending: nobody can sign in until you invite them.',
    );
    expect(createdText({ created: [1], skipped: [1] })).toMatch(/^1 account created; 1 skipped/);
    expect(invitedText({ invited: [1], refused: [] }, 'email')).toBe('1 invitation e-mailed.');
    expect(invitedText({ invited: [1, 2], refused: [1] }, 'phone')).toBe('2 sign-in PINs ready; 1 not invited.');
  });
});

describe('the Create accounts sheet', () => {
  const rows = [
    { empCode: 'W001', name: 'Asha', branch: 'Plant', department: 'Spinning' },
    { empCode: 'W002', name: 'Bikash', branch: 'Head office', department: 'Accounts' },
    { empCode: 'W003', name: 'Chandra', branch: 'Plant', department: null },
  ];
  it('filters by branch, department and text', () => {
    expect(filterCandidates(rows, { branch: 'Plant' }).map((r) => r.empCode)).toEqual(['W001', 'W003']);
    expect(filterCandidates(rows, { department: 'Accounts' }).map((r) => r.empCode)).toEqual(['W002']);
    expect(filterCandidates(rows, { q: 'chan' }).map((r) => r.empCode)).toEqual(['W003']);
    expect(distinctOptions(rows, 'department')).toEqual(['Accounts', 'Spinning']);
  });
});
