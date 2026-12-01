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

/** The required items of a step still missing: the step cannot be left forward until there are none. */
export const stillMissing = (step, items = []) => itemsOf(step, items).filter((i) => i.state === 'missing');

/** "Fill in X, Y and Z to continue." for the items still missing, or null. */
export function missingMessage(missing = [], verb = 'Fill in') {
  const labels = missing.map((i) => i.label);
  if (!labels.length) return null;
  const list = labels.length === 1 ? labels[0] : `${labels.slice(0, -1).join(', ')} and ${labels[labels.length - 1]}`;
  return `${verb} ${list} to continue.`;
}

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

/**
 * The profile fields that give each required item, by section; null means the whole section (a list: emergency
 * contacts, family, education). A bank account goes with its bank.
 */
export const ITEM_FIELDS = {
  dob: ['personal', ['dob']],
  gender: ['personal', ['gender']],
  marital_status: ['personal', ['maritalStatus']],
  blood_group: ['personal', ['bloodGroup']],
  phone: ['contact', ['personalPhone']],
  personal_email: ['contact', ['personalEmail']],
  address: ['contact', ['permanentAddress']],
  emergency: ['emergency', null],
  father: ['family', null],
  mother: ['family', null],
  grandfather: ['family', null],
  nominee: ['family', null],
  education: ['education', null],
  bank: ['bank', ['bankCode', 'bankAccount']],
  pan: ['ids', ['pan']],
  ssf_id: ['ids', ['ssfId']],
  citizenship: ['ids', ['citizenshipNo']],
  national_id: ['ids', ['nationalId']],
  passport: ['ids', ['passportNo', 'passportExpiry']],
  licence: ['ids', ['licenceNo', 'licenceExpiry', 'licenceCategory']],
};

/**
 * What a step shows first: for each of its sections, the fields of the required items still to give (missing, or
 * filled in here and not yet sent): `true` for a whole list section, an array of field keys otherwise. A section with
 * nothing to give is absent; everything else of the step goes under "Other details (optional)".
 */
export function neededFields(step, items = []) {
  const out = {};
  for (const i of itemsOf(step.key, items)) {
    if (!OPEN.has(i.state) || !ITEM_FIELDS[i.key]) continue;
    const [section, fields] = ITEM_FIELDS[i.key];
    if (!step.sections.includes(section)) continue;
    if (fields === null) out[section] = true;
    else if (out[section] !== true) out[section] = [...new Set([...(out[section] ?? []), ...fields])];
  }
  return out;
}

/** SectionForm's pick() for a section's needed fields, and for the rest of it. */
export const pickNeeded = (need) => (need === true ? () => true : (k) => (need ?? []).includes(k));
export const pickOther = (need) => (need === true ? () => false : (k) => !(need ?? []).includes(k));
