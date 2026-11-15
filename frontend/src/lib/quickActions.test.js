import { describe, expect, it } from 'vitest';
import { accessContext, canOpen, findPage } from './navigation';
import { QUICK_ACTIONS, quickActionsFor } from './quickActions';

describe('command palette quick actions', () => {
  it('each opens a real page', () => {
    for (const a of QUICK_ACTIONS) expect(findPage(a.path), a.path).not.toBeNull();
  });

  it('shows an employee only what they can open', () => {
    const ctx = accessContext({ roles: ['employee'], employeeId: 'e1' }, () => true, {});
    const ids = quickActionsFor((p) => canOpen(p, ctx)).map((a) => a.id);
    expect(ids).toContain('qa:leave');
    expect(ids).not.toContain('qa:payroll');
    expect(ids).not.toContain('qa:employee');
  });
});
