import { describe, expect, it } from 'vitest';
import { changeLink, changeText, changeTone } from './payChanges';

describe('pay changes', () => {
  it('describes each head before and after', () => {
    expect(changeText([{ code: 'BASIC', before: '40000.00', after: '45000.00' }])).toMatch(/^BASIC 40,000(\.00)? → 45,000(\.00)?$/);
    expect(changeText([{ code: 'GRADE', before: null, after: '2000.00' }])).toMatch(/^GRADE added 2,000/);
    expect(changeText([{ code: 'FUEL', before: '500.00', after: null }])).toMatch(/^FUEL removed \(was 500/);
    expect(changeText([])).toBe('');
    expect(changeText(undefined)).toBe('');
  });

  it('gives pending changes a warning tone and links to what decides them', () => {
    expect(changeTone('pending')).toBe('warning');
    expect(changeTone('approved')).toBe('success');
    expect(changeLink({ link: '/employees/requests' })).toBe('/employees/requests');
    expect(changeLink({})).toBeNull();
  });
});
