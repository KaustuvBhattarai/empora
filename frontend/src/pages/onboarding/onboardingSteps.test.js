import { describe, expect, it } from 'vitest';
import {
  canSubmit,
  keepSteps,
  missingMessage,
  neededFields,
  openSteps,
  pickNeeded,
  pickOther,
  progress,
  resumeAt,
  STEPS,
  stillMissing,
} from './onboardingSteps';
import { bigEnough, clampOffset, cropRect, outputSize } from './passportCrop';

const item = (key, step, state) => ({ key, step, state });
const items = [
  item('dob', 'about', 'done'),
  item('gender', 'about', 'done'),
  item('address', 'contact', 'missing'),
  item('emergency', 'contact', 'draft'),
  item('pan', 'ids', 'missing'),
  item('bank', 'bank', 'waiting'),
  item('doc:1', 'documents', 'missing'),
  item('photo', 'photo', 'waived'),
];

describe('which steps a person sees', () => {
  it('shows only the steps with something missing or filled in here, in order', () => {
    expect(openSteps(items)).toEqual(['contact', 'ids', 'documents']);
    // Family is never shown unless HR requires something there.
    expect(openSteps(items)).not.toContain('family');
    expect(openSteps([...items, item('father', 'family', 'missing')])).toContain('family');
  });

  it('keeps a step for the visit once shown, so an upload does not make the steps jump', () => {
    const after = items.map((i) => (i.key === 'doc:1' ? { ...i, state: 'waiting' } : i));
    expect(openSteps(after)).not.toContain('documents');
    expect(keepSteps(['contact', 'ids', 'documents'], after).map((s) => s.key)).toEqual(['contact', 'ids', 'documents']);
  });

  it('resumes at the first step with something missing, or the review', () => {
    const steps = keepSteps([], items);
    expect(resumeAt(steps, items)).toBe(0);
    const later = items.map((i) => (i.key === 'address' ? { ...i, state: 'draft' } : i));
    expect(resumeAt(steps, later)).toBe(1);
    const all = items.map((i) => ({ ...i, state: i.state === 'missing' ? 'draft' : i.state }));
    expect(resumeAt(steps, all)).toBe(steps.length);
  });

  it('counts what is given, and submits only when nothing is missing', () => {
    expect(progress(items)).toEqual({ done: 5, total: 8, percent: 63 });
    expect(progress([])).toEqual({ done: 0, total: 0, percent: 100 });
    expect(canSubmit(items)).toBe(false);
    expect(canSubmit(items.filter((i) => i.state !== 'missing'))).toBe(true);
  });
});

describe('what a step shows first', () => {
  const step = (key) => STEPS.find((s) => s.key === key);

  it('shows only the required ID numbers still to give; the rest is optional', () => {
    const ids = [item('pan', 'ids', 'missing'), item('ssf_id', 'ids', 'draft'), item('citizenship', 'ids', 'missing')];
    const need = neededFields(step('ids'), ids);
    expect(need).toEqual({ ids: ['pan', 'ssfId', 'citizenshipNo'] });
    expect(['pan', 'ssfId', 'citizenshipNo'].every(pickNeeded(need.ids))).toBe(true);
    expect(['nationalId', 'passportNo', 'licenceNo', 'citId', 'pfId', 'citizenshipDistrict'].some(pickNeeded(need.ids))).toBe(false);
    expect(pickOther(need.ids)('passportNo')).toBe(true);
    expect(pickOther(need.ids)('pan')).toBe(false);
  });

  it('leaves out what is on file or waiting for HR', () => {
    const ids = [item('pan', 'ids', 'done'), item('citizenship', 'ids', 'waiting'), item('ssf_id', 'ids', 'missing')];
    expect(neededFields(step('ids'), ids)).toEqual({ ids: ['ssfId'] });
  });

  it('shows a list section whole, and a section with nothing to give only under the optional details', () => {
    const need = neededFields(step('contact'), items);
    expect(need).toEqual({ contact: ['permanentAddress'], emergency: true });
    expect(pickOther(need.emergency)('contacts')).toBe(false);
    const onlyAddress = neededFields(step('contact'), [item('address', 'contact', 'missing')]);
    expect(onlyAddress.emergency).toBeUndefined();
    expect(pickOther(onlyAddress.emergency)('contacts')).toBe(true);
  });

  it('asks for the bank with the account number', () => {
    expect(neededFields(step('bank'), [item('bank', 'bank', 'missing')])).toEqual({ bank: ['bankCode', 'bankAccount'] });
  });
});

describe('the passport photo crop', () => {
  const img = { width: 3000, height: 4000 };
  const frame = { width: 280, height: 360 };

  it('covers the frame and crops 35 x 45 from the middle', () => {
    const r = cropRect(img, frame, 1, 0, 0);
    expect(r.sw / r.sh).toBeCloseTo(35 / 45, 5);
    expect(r.sx + r.sw / 2).toBeCloseTo(1500, 5);
    expect(r.sy + r.sh / 2).toBeCloseTo(2000, 5);
    expect(outputSize(r)).toEqual({ width: 900, height: 1157 });
  });

  it('never leaves a gap in the frame and never enlarges a small photo', () => {
    const c = clampOffset(img, frame, 1, 999, -999);
    expect(c.x).toBe(0);
    expect(c.y).toBeCloseTo(-(4000 * (280 / 3000) - 360) / 2, 5);
    const small = { width: 300, height: 400 };
    const r = cropRect(small, frame, 1, 0, 0);
    expect(bigEnough(r)).toBe(false);
    expect(outputSize(r).width).toBeLessThan(350);
    expect(bigEnough(cropRect(img, frame, 2, 0, 0))).toBe(true);
  });
});

describe('a step cannot be left forward while something required is missing', () => {
  const items = [
    { key: 'dob', step: 'about', label: 'Date of birth', state: 'missing' },
    { key: 'gender', step: 'about', label: 'Gender', state: 'draft' },
    { key: 'address', step: 'contact', label: 'Permanent address', state: 'missing' },
    { key: 'phone', step: 'contact', label: 'Personal phone', state: 'missing' },
    { key: 'emergency', step: 'contact', label: 'Emergency contact', state: 'done' },
  ];
  it('lists only the missing items of that step', () => {
    expect(stillMissing('about', items).map((i) => i.key)).toEqual(['dob']);
    expect(stillMissing('contact', items).map((i) => i.key)).toEqual(['address', 'phone']);
    expect(stillMissing('bank', items)).toEqual([]);
  });
  it('says what to fill in, in plain words', () => {
    expect(missingMessage(stillMissing('about', items))).toBe('Fill in Date of birth to continue.');
    expect(missingMessage(stillMissing('contact', items))).toBe('Fill in Permanent address and Personal phone to continue.');
    expect(missingMessage([{ label: 'A' }, { label: 'B' }, { label: 'C' }], 'Upload')).toBe('Upload A, B and C to continue.');
    expect(missingMessage([])).toBeNull();
  });
});
