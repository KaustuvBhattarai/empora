import { describe, expect, it } from 'vitest';
import { placementsFromPlaces } from './compose';
import {
  addPeople,
  assignPlaces,
  dropWho,
  fieldSummary,
  moveSigner,
  peopleFromDraft,
  peopleProblem,
  setRole,
  signersBody,
  signingOrder,
  unassignedPlaces,
} from './recipients';

const sig = { page: 0, kind: 'signature', x: 0.1, y: 0.1, w: 0.2, h: 0.05 };
const date = { page: 0, kind: 'date', x: 0.1, y: 0.2, w: 0.15, h: 0.03, calendar: 'bs' };
const text = { page: 0, kind: 'text', x: 0.1, y: 0.3, w: 0.2, h: 0.03, label: 'ID', required: true };
const person = (id, role = 'sign', placements = []) => ({ employeeId: id, name: id.toUpperCase(), role, placements });

describe('switching someone to "Gets a copy"', () => {
  it('strips their fields and keeps everyone else', () => {
    const people = [person('a', 'sign', [sig, date, text]), person('b', 'sign', [sig])];
    const out = setRole(people, 0, 'view');
    expect(out[0]).toMatchObject({ employeeId: 'a', role: 'view', placements: [] });
    expect(out[1]).toBe(people[1]);
  });

  it('keeps fields when made a signer again', () => {
    const out = setRole([person('a', 'view')], 0, 'sign');
    expect(out[0]).toMatchObject({ role: 'sign', placements: [] });
  });

  it('frees the places they were chosen for', () => {
    const people = setRole([person('a', 'sign', [sig])], 0, 'view');
    const who = dropWho({ company: { employeeId: 'a' }, recipient: { employeeId: 'x' } }, people);
    expect(who).toEqual({ company: null, recipient: null });
  });
});

describe('what stops the people and fields step', () => {
  it('needs at least one signer', () => {
    expect(peopleProblem([])).toMatch(/at least one person who signs/);
    expect(peopleProblem([person('a', 'view')])).toMatch(/at least one person who signs/);
  });

  it('needs a signature box for every signer, never for a copy', () => {
    expect(peopleProblem([person('a', 'sign', [date]), person('b', 'view')])).toBe('Place a signature box for A.');
    expect(peopleProblem([person('a', 'sign', [sig]), person('b', 'view')])).toBeNull();
  });

  it('blocks a copy with fields', () => {
    expect(peopleProblem([person('a', 'sign', [sig]), person('b', 'view', [sig])])).toMatch(/B only gets a copy/);
  });

  it('blocks places nobody is chosen for', () => {
    expect(peopleProblem([person('a', 'sign', [sig])], { unassigned: ['company'] })).toBe('Choose who signs for the company.');
    expect(peopleProblem([person('a', 'sign', [sig])], { unassigned: ['company', 'recipient'] })).toMatch(/company and who/);
  });

  it('wants labels on typed fields and HR’s own fields filled', () => {
    expect(peopleProblem([person('a', 'sign', [sig, { ...text, label: ' ' }])])).toMatch(/label/);
    expect(peopleProblem([person('a', 'sign', [sig])], { prefilled: [{ ...text, value: '' }] })).toMatch(/your own fields/);
  });
});

describe('places from a written document', () => {
  const placed = placementsFromPlaces([
    { who: 'company', kind: 'signature', page: 0, x: 0.1, y: 0.8, w: 0.3, h: 0.05 },
    { who: 'company', kind: 'date', page: 0, x: 0.1, y: 0.86, w: 0.2, h: 0.02 },
    { who: 'recipient', kind: 'signature', page: 0, x: 0.6, y: 0.8, w: 0.3, h: 0.05 },
  ]);

  it('lists the groups nobody is chosen for', () => {
    expect(unassignedPlaces(placed, { company: null, recipient: { employeeId: 'e1' } })).toEqual(['company']);
    expect(unassignedPlaces({ company: [], recipient: [] }, {})).toEqual([]);
  });

  it('adds whoever is chosen as a signer with the group’s fields', () => {
    const out = assignPlaces([], placed, { company: { employeeId: 'e2', name: 'Ram' }, recipient: null });
    expect(out).toHaveLength(1);
    expect(out[0]).toMatchObject({ employeeId: 'e2', name: 'Ram', role: 'sign' });
    expect(out[0].placements).toHaveLength(2);
  });

  it('makes a copy chosen for a place a signer, and keeps other copies as they are', () => {
    const people = [person('e1', 'view'), person('e9', 'view')];
    const out = assignPlaces(people, placed, { company: null, recipient: { employeeId: 'e1', name: 'E1' } });
    expect(out.find((p) => p.employeeId === 'e1')).toMatchObject({ role: 'sign' });
    expect(out.find((p) => p.employeeId === 'e1').placements).toHaveLength(1);
    expect(out.find((p) => p.employeeId === 'e9')).toMatchObject({ role: 'view', placements: [] });
  });

  it('moves the group when someone else is chosen', () => {
    let out = assignPlaces([], placed, { company: { employeeId: 'e2', name: 'Ram' }, recipient: null });
    out = assignPlaces(out, placed, { company: { employeeId: 'e3', name: 'Sita' }, recipient: null });
    expect(out.map((p) => [p.employeeId, p.placements.length])).toEqual([['e3', 2]]);
  });
});

describe('the request body', () => {
  it('sends each person’s role, and no fields for a copy', () => {
    const body = signersBody([person('a', 'sign', [sig, { ...date, composed: 'company' }]), person('b', 'view', [sig])]);
    expect(body[0]).toMatchObject({ employeeId: 'a', role: 'sign' });
    expect(body[0].placements).toHaveLength(2);
    expect(body[0].placements[1]).toEqual({ page: 0, kind: 'date', x: 0.1, y: 0.2, w: 0.15, h: 0.03, calendar: 'bs' });
    expect(body[1]).toEqual({ employeeId: 'b', role: 'view' });
  });

  it('reads a draft’s roles back (older drafts: everyone signs)', () => {
    const people = peopleFromDraft({
      signers: [
        { employeeId: 'a', name: 'A', role: 'sign', placements: [sig] },
        { employeeId: 'b', name: 'B', role: 'view', placements: [] },
        { employeeId: 'c', name: 'C', placements: [sig] },
      ],
    });
    expect(people.map((p) => [p.employeeId, p.role, p.placements.length])).toEqual([
      ['a', 'sign', 1],
      ['b', 'view', 0],
      ['c', 'sign', 1],
    ]);
    expect(peopleFromDraft(null)).toEqual([]);
  });
});

describe('the list and the signing order', () => {
  it('adds new people as signers, once', () => {
    const out = addPeople([person('a')], ['a', 'b', 'b'], [{ id: 'b', name_en: 'Bina' }]);
    expect(out.map((p) => [p.employeeId, p.name, p.role])).toEqual([
      ['a', 'A', 'sign'],
      ['b', 'Bina', 'sign'],
    ]);
  });

  it('numbers signers only and moves past copies', () => {
    const people = [person('a'), person('c', 'view'), person('b')];
    expect(signingOrder(people)).toEqual({ a: 1, b: 2 });
    const moved = moveSigner(people, 2, -1);
    expect(moved.map((p) => p.employeeId)).toEqual(['b', 'c', 'a']);
    expect(moveSigner(people, 0, -1)).toBe(people);
    expect(moveSigner(people, 1, 1)).toBe(people);
  });

  it('sums up fields', () => {
    expect(fieldSummary([])).toBe('No fields');
    expect(fieldSummary([sig, sig, date])).toBe('2 signatures, date');
  });
});
