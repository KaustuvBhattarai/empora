import { describe, expect, it } from 'vitest';
import {
  approvalTypeFor,
  CHANGE_FIELDS,
  eventListParams,
  eventReady,
  eventsFiltered,
  eventState,
  eventStateOf,
  lineValue,
  listChoices,
  reasonField,
  reasonTexts,
  stateTabLabel,
} from './careerEvents';

const F = { state: 'waiting', from: '', to: '', employeeId: '', category: '', branchId: '', orgUnitId: '', page: 1 };

describe('employee events register (EV-9)', () => {
  it('reads the state tab', () => {
    expect(eventStateOf('applied')).toBe('applied');
    expect(eventStateOf('approved')).toBe('waiting');
    expect(eventState('waiting')).toMatchObject({ label: 'Waiting', tone: 'warning' });
    expect(stateTabLabel('declined', { declined: 2 })).toBe('Declined (2)');
    expect(stateTabLabel('applied')).toBe('Applied');
  });

  it('sends only well-formed filters', () => {
    expect(eventListParams(F, 50)).toEqual({ state: 'waiting', page: 1, pageSize: 50 });
    expect(eventListParams({ ...F, state: 'applied', from: '2026-01-01', to: 'x', category: 'transfer', page: '2' }, 25)).toEqual({
      state: 'applied',
      page: 2,
      pageSize: 25,
      from: '2026-01-01',
      category: 'transfer',
    });
    expect(eventsFiltered(F)).toBe(false);
    expect(eventsFiltered({ ...F, branchId: 'b' })).toBe(true);
  });

  it('knows which approval chain an event goes through', () => {
    expect(approvalTypeFor('transfer', {}, true)).toBe('transfer');
    expect(approvalTypeFor('transfer', {}, false)).toBeNull();
    expect(approvalTypeFor('note', {}, true)).toBeNull();
    expect(approvalTypeFor('separation', { separationType: 'termination' }, true)).toBe('termination');
    expect(approvalTypeFor('separation', { separationType: 'resignation' }, true)).toBe('separation');
  });

  it('shows dates in before and after in the page format', () => {
    const fmt = (d) => `BS ${d}`;
    expect(lineValue('2026-05-01', fmt)).toBe('BS 2026-05-01');
    expect(lineValue('Birgunj', fmt)).toBe('Birgunj');
    expect(lineValue(null, fmt)).toBe('—');
  });
});

describe("Rigo's single-change events and the event reason (AD-13, CH-6)", () => {
  it('sends the new events through their own approval chain', () => {
    for (const kind of ['level_change', 'functional_title_change', 'status_change', 'unit_transfer', 'location_transfer']) {
      expect(approvalTypeFor(kind, {}, true)).toBe(kind);
      expect(CHANGE_FIELDS[kind].key).toBeTruthy();
    }
    expect(CHANGE_FIELDS.status_change.key).toBe('workerCategoryId');
    expect(CHANGE_FIELDS.unit_transfer.list).toBe('business-units');
  });

  it('offers the switched-on items of a list by name', () => {
    const items = [
      { id: '1', name_en: 'Senior', active: true },
      { id: '2', name_en: 'Old', active: false },
    ];
    expect(listChoices(items)).toEqual([{ value: 'Senior', label: 'Senior' }]);
    expect(listChoices(null)).toEqual([]);
  });

  it('asks for a reason from the catalogue only when the event has reasons', () => {
    const reasons = [
      { id: 'a', text: 'Promotion', active: true },
      { id: 'b', text: 'Old', active: false },
    ];
    const listed = reasonField('level_change', reasons);
    expect(listed).toEqual({ mode: 'select', required: true, options: [{ value: 'a', label: 'Promotion' }] });
    expect(reasonField('unit_transfer', [])).toMatchObject({ mode: 'text', required: false });
    expect(reasonField('note', undefined)).toMatchObject({ mode: 'none', required: false });
    const form = { effectiveDate: '2026-12-01', details: {} };
    expect(eventReady(form, 'emp', listed)).toBe(false);
    expect(eventReady({ ...form, details: { reasonId: 'a' } }, 'emp', listed)).toBe(true);
    expect(eventReady(form, 'emp', reasonField('unit_transfer', []))).toBe(true);
    expect(eventReady(form, null, reasonField('unit_transfer', []))).toBe(false);
    expect(reasonTexts(reasons)).toEqual(['Promotion']);
  });
});
