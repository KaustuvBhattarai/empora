import { describe, expect, it } from 'vitest';
import { ATTENTION_TARGETS, attentionTarget } from './attention';
import { findPage } from './navigation';

// The kinds hajiri/dashboard/services.py executive() puts in needsAttention.
const SERVER_KINDS = ['device_offline', 'unmapped_punches', 'ot_unapproved', 'leave_overdue'];

describe('Overview needs-attention links', () => {
  it('sends every kind the server reports to a real page other than the Overview', () => {
    for (const kind of SERVER_KINDS) {
      const target = attentionTarget(kind);
      expect(target, kind).not.toBeNull();
      expect(target.to.split('?')[0]).not.toBe('/overview');
      expect(findPage(target.to), `${kind} -> ${target.to}`).not.toBeNull();
      expect(target.action.length).toBeGreaterThan(0);
    }
    expect(Object.keys(ATTENTION_TARGETS).sort()).toEqual([...SERVER_KINDS].sort());
  });

  it('gives an unknown kind no link instead of a link back to the Overview', () => {
    expect(attentionTarget('something_new')).toBeNull();
  });

  it('opens the filtered list where one exists', () => {
    expect(attentionTarget('leave_overdue').to).toBe('/approvals?kind=leave_request');
    expect(attentionTarget('unmapped_punches').to).toBe('/settings/devices?tab=unmapped');
  });
});
