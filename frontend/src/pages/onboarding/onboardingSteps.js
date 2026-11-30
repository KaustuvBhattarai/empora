/**
 * Which onboarding steps a person sees, where they start, and how far along they are. The server lists the required
 * items with their step and state (people/onboarding.py): on file ('done'), waiting for HR ('waiting'), filled in
 * here ('draft'), excused by HR ('waived') or 'missing'. Only the steps with something missing or filled in here are
 * shown, and a step stays for the visit once it was shown, so finishing an upload does not make the steps jump.
 */

export const STEPS = [
  { key: 'about', title: 'About you', sections: ['personal'] },
  { key: 'contact', title: 'Contact and emergency contact', sections: ['contact', 'emergency'] },
  { key: 'family', title: 'Family', sections: ['family'] },
  { key: 'education', title: 'Education', sections: ['education'] },
  { key: 'bank', title: 'Bank', sections: ['bank'] },
  { key: 'ids', title: 'ID numbers', sections: ['ids'] },
  { key: 'documents', title: 'Documents', sections: [] },
  { key: 'photo', title: 'Passport photo', sections: [] },
];

const OPEN = new Set(['missing', 'draft']);

/** The step keys with something to do (missing, or filled in but not yet sent). */
export function openSteps(items = []) {
  const keys = new Set(items.filter((i) => OPEN.has(i.state)).map((i) => i.step));
  return STEPS.filter((s) => keys.has(s.key)).map((s) => s.key);
}

/** The steps to show: those shown before in this visit, and any that has something to do now, in the usual order. */
export function keepSteps(shown = [], items = []) {
  const keys = new Set([...shown, ...openSteps(items)]);
  return STEPS.filter((s) => keys.has(s.key));
}

/** Where to resume: the first shown step with something missing, else the review (its index is steps.length). */
export function resumeAt(steps = [], items = []) {
  const missing = new Set(items.filter((i) => i.state === 'missing').map((i) => i.step));
  const i = steps.findIndex((s) => missing.has(s.key));
  return i === -1 ? steps.length : i;
}

/** How many required items are given (anything but missing) out of all. */
export function progress(items = []) {
  const done = items.filter((i) => i.state !== 'missing').length;
  return { done, total: items.length, percent: items.length ? Math.round((done / items.length) * 100) : 100 };
}

/** The required items of one step. */
export const itemsOf = (step, items = []) => items.filter((i) => i.step === step);

/** Every required item is given: the employee can submit. */
export const canSubmit = (items = []) => items.every((i) => i.state !== 'missing');

/** An item's state as a status dot and word (StatusBadge tones). */
export const ITEM_STATE = {
  done: { tone: 'success', label: 'On file' },
  waiting: { tone: 'info', label: 'Waiting for HR' },
  draft: { tone: 'neutral', label: 'Filled in' },
  waived: { tone: 'neutral', label: 'Not needed' },
  missing: { tone: 'warning', label: 'Missing' },
};
