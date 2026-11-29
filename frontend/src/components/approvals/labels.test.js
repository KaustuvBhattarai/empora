import { describe, expect, it } from 'vitest';
import { stepLabel } from './labels';

describe('stepLabel', () => {
  it('uses the label a company gave the step', () => {
    expect(stepLabel({ kind: 'role', role: 'hr', label: 'People team' })).toBe('People team');
  });

  it('names a step by its kind, and a role step by its role', () => {
    expect(stepLabel({ kind: 'manager' })).toBe('Line manager');
    expect(stepLabel({ role: 'manager' })).toBe('Line manager');
    expect(stepLabel({ kind: 'department_head' })).toBe('Department head');
    expect(stepLabel({ role: 'hr' })).toBe('HR');
    expect(stepLabel({ kind: 'role', role: 'payroll_admin' })).toBe('Payroll admin');
  });

  it('puts an unknown code into words, never a code', () => {
    expect(stepLabel({ role: 'site_supervisor' })).toBe('Site supervisor');
    expect(stepLabel({ kind: 'cost_centre_owner' })).toBe('Cost centre owner');
    expect(stepLabel({})).toBe('Approver');
    expect(stepLabel(null)).toBe('Approver');
  });
});
