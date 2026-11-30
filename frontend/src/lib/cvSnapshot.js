/*
 * The employee CV snapshot (docs/rigo-parity CH-20): Rigo's "Download Options" sections and the choice HR keeps from
 * one person to the next. Unit-tested in cvSnapshot.test.js.
 */

/** Rigo's sections, in its order; the first four are ticked until HR chooses. */
export const CV_SECTIONS = [
  { value: 'personal', label: 'Personal info' },
  { value: 'job', label: 'Job information' },
  { value: 'contact', label: 'Contact information' },
  { value: 'education', label: 'Education & qualification' },
  { value: 'experience', label: 'Experience' },
  { value: 'promotions', label: 'Promotions' },
  { value: 'transfers', label: 'Transfer and movement' },
  { value: 'pay', label: 'Pay changes' },
  { value: 'performance', label: 'Performance history' },
  { value: 'disciplinary', label: 'Disciplinary records' },
  { value: 'skills', label: 'Knowledge, skills and other abilities' },
  { value: 'trainings', label: 'Trainings' },
  { value: 'publications', label: 'Publications' },
  { value: 'awards', label: 'Award and recognition' },
  { value: 'family', label: 'Address & family' },
];
export const CV_DEFAULT = ['personal', 'job', 'contact', 'education'];
const KEY = 'empora.cvSections';

/** Known sections only, in Rigo's order; none means the default four. */
export function cleanSections(list) {
  const set = new Set(Array.isArray(list) ? list : []);
  const out = CV_SECTIONS.map((s) => s.value).filter((v) => set.has(v));
  return out.length ? out : [...CV_DEFAULT];
}

/** The sections this browser last printed with (kept per viewer, so the next person's CV starts the same). */
export function loadSections(storage = globalThis.localStorage) {
  try {
    return cleanSections(JSON.parse(storage?.getItem(KEY) ?? 'null'));
  } catch {
    return [...CV_DEFAULT];
  }
}

export function saveSections(list, storage = globalThis.localStorage) {
  try {
    storage?.setItem(KEY, JSON.stringify(cleanSections(list)));
  } catch {
    // Private windows and blocked storage: the choice just is not remembered.
  }
}

export function snapshotUrl(employeeId, sections) {
  return `/api/v1/employees/${employeeId}/snapshot?sections=${encodeURIComponent(cleanSections(sections).join(','))}`;
}
