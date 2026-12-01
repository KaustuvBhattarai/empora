/*
 * Letter templates (EV-18), as RigoHR's HR Letter Templates: page sizes and orientation, the custom inputs a template
 * asks for when a letter is issued, the event a template is the letter of, and turning a plain-text template into
 * formatted text for the editor.
 */

export const PAGE_SIZES = [
  { value: 'A4', label: 'A4' },
  { value: 'A5', label: 'A5' },
  { value: 'Letter', label: 'Letter' },
  { value: 'Legal', label: 'Legal' },
];

export const ORIENTATIONS = [
  { value: 'portrait', label: 'Portrait' },
  { value: 'landscape', label: 'Landscape' },
];

export const DEFAULT_MARGINS = { top: 18, right: 20, bottom: 18, left: 20 };

// RigoHR's custom input types.
export const INPUT_TYPES = [
  { value: 'letter_number', label: 'Letter number' },
  { value: 'number', label: 'Number' },
  { value: 'short_text', label: 'Short text' },
  { value: 'long_text', label: 'Long text' },
  { value: 'date', label: 'Date' },
  { value: 'bs_date', label: 'Date in BS' },
];

// The events a template can be the letter of (RigoHR's Event Letters, one template per event).
export const EVENT_KINDS = [
  { value: 'hire', label: 'Hire' },
  { value: 'promotion', label: 'Promotion' },
  { value: 'transfer', label: 'Transfer' },
  { value: 'designation_change', label: 'Designation change' },
  { value: 'grade_change', label: 'Grade change' },
  { value: 'manager_change', label: 'Manager change' },
  { value: 'employment_type_change', label: 'Employment type change' },
  { value: 'level_change', label: 'Level change' },
  { value: 'functional_title_change', label: 'Functional title change' },
  { value: 'status_change', label: 'Status change' },
  { value: 'unit_transfer', label: 'Unit transfer' },
  { value: 'location_transfer', label: 'Location transfer' },
  { value: 'confirmation', label: 'Confirmation' },
  { value: 'salary_revision', label: 'Salary revision' },
  { value: 'separation', label: 'Separation' },
  { value: 'rehire', label: 'Rehire' },
  { value: 'acting', label: 'Acting' },
  { value: 'deputation', label: 'Deputation' },
  { value: 'suspension', label: 'Suspension' },
  { value: 'leave_of_absence', label: 'Leave of absence' },
];

/** An input's placeholder key from its name: "Board meeting date" -> "board_meeting_date" (it starts with a letter). */
export function inputKey(label) {
  return (label ?? '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^[^a-z]+|_+$/g, '')
    .slice(0, 30);
}

/** The inputs with keys filled from their names, each key once; rows without a name are left out. */
export function cleanInputs(rows) {
  const seen = new Set();
  const out = [];
  for (const r of rows ?? []) {
    const label = (r.label ?? '').trim();
    const key = r.key || inputKey(label);
    if (!label || !key || seen.has(key)) continue;
    seen.add(key);
    out.push({ key, label, type: r.type || 'short_text', required: !!r.required });
  }
  return out;
}

/** Whether every required input has a value. */
export function inputsReady(defs, values) {
  return (defs ?? []).every((d) => !d.required || String(values?.[d.key] ?? '').trim() !== '');
}

/** The values to send: trimmed, empty ones left out. */
export function inputValues(defs, values) {
  const out = {};
  for (const d of defs ?? []) {
    const v = String(values?.[d.key] ?? '').trim();
    if (v) out[d.key] = v;
  }
  return out;
}

const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const inline = (s) => esc(s).replace(/\*\*([^*\n]+)\*\*/g, '<b>$1</b>');

/** A plain-text template (blank line = paragraph, "- " = list, **bold**) as the formatted editor's HTML. */
export function textToHtml(text) {
  const blocks = (text ?? '')
    .replace(/\r\n?/g, '\n')
    .split(/\n\s*\n/)
    .map((b) => b.trim())
    .filter(Boolean);
  return blocks
    .map((b) => {
      const lines = b.split('\n');
      const out = [];
      let para = [];
      let list = [];
      const flush = () => {
        if (para.length) out.push(`<p>${para.join('<br>')}</p>`);
        if (list.length) out.push(`<ul>${list.join('')}</ul>`);
        para = [];
        list = [];
      };
      for (const ln of lines) {
        const m = /^\s*[-•]\s+(.*)$/.exec(ln);
        if (m) {
          if (para.length) {
            out.push(`<p>${para.join('<br>')}</p>`);
            para = [];
          }
          list.push(`<li>${inline(m[1])}</li>`);
        } else {
          if (list.length) {
            out.push(`<ul>${list.join('')}</ul>`);
            list = [];
          }
          para.push(inline(ln));
        }
      }
      flush();
      return out.join('');
    })
    .join('');
}

/** The placeholder groups with the template's own inputs added as the last group. */
export function withInputs(groups, inputs) {
  const own = cleanInputs(inputs).map((i) => ({ key: `input.${i.key}`, label: i.label }));
  return own.length ? [...(groups ?? []), { group: 'inputs', label: 'This template’s inputs', placeholders: own }] : (groups ?? []);
}
