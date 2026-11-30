import { describe, expect, it } from 'vitest';
import { changeSummary, reasonText, replacementOptions, replaceReady } from './approverReview';

describe('approver update', () => {
  it('says why an approver is to be reviewed', () => {
    expect(reasonText({ kind: 'exit', detail: 'last working day 2083-09-15' })).toBe('Exit in progress: last working day 2083-09-15');
    expect(reasonText({ kind: 'left' })).toBe('Left the company');
  });

  it('sums up what a replacement changed', () => {
    expect(changeSummary({ flows: 2, groups: 1, delegations: 0, requests: 3 })).toBe('2 flow steps, 1 group and 3 waiting requests');
    expect(changeSummary({ requests: 1 })).toBe('1 waiting request');
    expect(changeSummary({})).toBe('Nothing named them');
  });

  it('offers active users other than the one replaced, and needs a note', () => {
    const users = [
      { id: 'a', name: 'A', status: 'active' },
      { id: 'b', name: 'B', status: 'active' },
      { id: 'c', name: 'C', status: 'disabled' },
    ];
    expect(replacementOptions(users, 'a')).toEqual([{ value: 'b', label: 'B' }]);
    expect(replaceReady({ fromUserId: 'a', toUserId: 'b', note: 'Left' })).toBe(true);
    expect(replaceReady({ fromUserId: 'a', toUserId: 'a', note: 'Left' })).toBe(false);
    expect(replaceReady({ fromUserId: 'a', toUserId: 'b', note: ' x ' })).toBe(false);
  });
});
