import { describe, expect, it } from 'vitest';
import {
  byDirection,
  defaultFolder,
  folderCounts,
  folderOf,
  foldersFor,
  isOverdue,
  mergeRequests,
  parseFolder,
  signerNames,
  visibleRows,
} from './signingFolders';

const req = (id, status, extra = {}) => ({ id, title: `Doc ${id}`, status, signers: [], createdAt: `2026-01-0${id}T00:00:00Z`, ...extra });
const me = (myTurn, status = 'pending') => ({ me: { myTurn, status } });

describe('mergeRequests', () => {
  it('joins the received and the sent copy of one request and tags each side', () => {
    const mine = [req(1, 'sent', me(true)), req(2, 'completed', me(false, 'signed'))];
    const sent = [req(1, 'sent'), req(3, 'draft')];
    const rows = mergeRequests(mine, sent);
    expect(rows).toHaveLength(3);
    const one = rows.find((r) => r.id === 1);
    expect(one).toMatchObject({ received: true, sent: true, me: { myTurn: true } });
    expect(rows.find((r) => r.id === 2)).toMatchObject({ received: true, sent: false });
    expect(rows.find((r) => r.id === 3)).toMatchObject({ received: false, sent: true, me: null });
  });
  it('takes missing lists as empty', () => {
    expect(mergeRequests(undefined, null)).toEqual([]);
  });
});

describe('folderOf', () => {
  const rows = mergeRequests(
    [req(1, 'sent', me(true)), req(2, 'sent', me(false, 'signed')), req(3, 'sent', me(false)), req(4, 'completed', me(false, 'signed'))],
    [req(5, 'sent'), req(6, 'draft'), req(7, 'declined'), req(8, 'voided'), req(1, 'sent')],
  );
  const f = (id) => folderOf(rows.find((r) => r.id === id));
  it('puts my turn in Action required, even when the company sent it', () => expect(f(1)).toBe('action'));
  it('puts out-for-signing ones that are not my turn in Waiting for others', () => {
    expect(f(2)).toBe('waiting');
    expect(f(3)).toBe('waiting');
    expect(f(5)).toBe('waiting');
  });
  it('files the rest by status', () => {
    expect(f(4)).toBe('completed');
    expect(f(6)).toBe('drafts');
    expect(f(7)).toBe('declined');
    expect(f(8)).toBe('voided');
  });
  it('counts each request once per folder and all of them in All', () => {
    expect(folderCounts(rows)).toEqual({ action: 1, waiting: 3, drafts: 1, completed: 1, declined: 1, voided: 1, all: 8 });
  });
  it('filters by direction', () => {
    expect(byDirection(rows, 'received').map((r) => r.id)).toEqual([1, 2, 3, 4]);
    expect(
      byDirection(rows, 'sent')
        .map((r) => r.id)
        .sort(),
    ).toEqual([1, 5, 6, 7, 8]);
    expect(byDirection(rows, 'all')).toHaveLength(8);
  });
  it('a sent row is never my turn without my signer record', () => {
    expect(folderOf({ ...req(9, 'sent'), received: false, me: { myTurn: true } })).toBe('waiting');
  });
});

describe('defaultFolder and parseFolder', () => {
  it('opens Action required when something waits for me', () => {
    expect(defaultFolder({ action: 2 }, { isHr: true, employee: true })).toBe('action');
  });
  it('opens Waiting for others for HR without an employee record, else All', () => {
    expect(defaultFolder({ action: 0 }, { isHr: true, employee: false })).toBe('waiting');
    expect(defaultFolder({ action: 0 }, { isHr: true, employee: true })).toBe('all');
    expect(defaultFolder({ action: 0 }, { isHr: false, employee: true })).toBe('all');
  });
  it('accepts only known folders, Drafts only for HR', () => {
    expect(parseFolder('waiting', false)).toBe('waiting');
    expect(parseFolder('drafts', false)).toBeNull();
    expect(parseFolder('drafts', true)).toBe('drafts');
    expect(parseFolder('nope', true)).toBeNull();
    expect(parseFolder(null, true)).toBeNull();
    expect(foldersFor(false).map((x) => x.id)).not.toContain('drafts');
  });
});

describe('visibleRows', () => {
  const rows = mergeRequests(
    [],
    [
      req(1, 'sent', { title: 'Offer letter', sentAt: '2026-02-01T00:00:00Z', dueOn: '2026-03-10' }),
      req(2, 'sent', { title: 'NDA', sentAt: '2026-02-03T00:00:00Z' }),
      req(3, 'completed', { title: 'Offer letter v2', sentAt: '2026-02-02T00:00:00Z', dueOn: '2026-03-01' }),
    ],
  );
  const ids = (o) => visibleRows(rows, o).map((r) => r.id);
  it('sorts newest first by default, oldest, or by due date with none last', () => {
    expect(ids({})).toEqual([2, 3, 1]);
    expect(ids({ sort: 'oldest' })).toEqual([1, 3, 2]);
    expect(ids({ sort: 'due' })).toEqual([3, 1, 2]);
  });
  it('keeps the folder and searches titles, ignoring case', () => {
    expect(ids({ folder: 'waiting' })).toEqual([2, 1]);
    expect(ids({ search: 'OFFER' })).toEqual([3, 1]);
    expect(ids({ folder: 'completed', search: 'nda' })).toEqual([]);
  });
});

describe('row details', () => {
  it('names the first two signers and how many more', () => {
    const s = (n) => ({ name: n });
    expect(signerNames({ signers: [s('Rita')] })).toBe('Rita');
    expect(signerNames({ signers: [s('Rita'), s('Hari'), s('Sita'), s('Gita')] })).toBe('Rita, Hari +2');
  });
  it('is overdue only when out for signing past its due date', () => {
    expect(isOverdue({ status: 'sent', dueOn: '2026-01-01' }, '2026-01-02')).toBe(true);
    expect(isOverdue({ status: 'sent', dueOn: '2026-01-02' }, '2026-01-02')).toBe(false);
    expect(isOverdue({ status: 'completed', dueOn: '2026-01-01' }, '2026-01-02')).toBe(false);
    expect(isOverdue({ status: 'sent', dueOn: null }, '2026-01-02')).toBe(false);
  });
});
