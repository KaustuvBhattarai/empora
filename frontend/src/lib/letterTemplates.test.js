import { describe, expect, it } from 'vitest';
import { cleanInputs, inputKey, inputsReady, inputValues, textToHtml, withInputs } from './letterTemplates';

describe('letter templates', () => {
  it('keys custom inputs from their names, once each', () => {
    expect(inputKey(' Board meeting date ')).toBe('board_meeting_date');
    expect(inputKey('2nd witness')).toBe('nd_witness');
    expect(
      cleanInputs([
        { label: 'Meeting date', type: 'bs_date', required: true },
        { label: 'Meeting date', type: 'date' },
        { label: '  ', type: 'number' },
      ]),
    ).toEqual([{ key: 'meeting_date', label: 'Meeting date', type: 'bs_date', required: true }]);
  });

  it('checks and sends the values', () => {
    const defs = [
      { key: 'no', label: 'No', type: 'letter_number', required: true },
      { key: 'note', label: 'Note', type: 'long_text' },
    ];
    expect(inputsReady(defs, { note: 'x' })).toBe(false);
    expect(inputsReady(defs, { no: ' 12 ' })).toBe(true);
    expect(inputValues(defs, { no: ' 12 ', note: ' ' })).toEqual({ no: '12' });
  });

  it('turns a plain template into formatted text, escaping it', () => {
    expect(textToHtml('Dear {{employee.name}},\n\nTerms:\n- **Pay** <b>\n- Place\n\nThanks')).toBe(
      '<p>Dear {{employee.name}},</p><p>Terms:</p><ul><li><b>Pay</b> &lt;b&gt;</li><li>Place</li></ul><p>Thanks</p>',
    );
  });

  it('adds the template’s inputs to the placeholder groups', () => {
    const g = withInputs([{ group: 'employee', label: 'Employee', placeholders: [] }], [{ label: 'Ref', type: 'short_text' }]);
    expect(g[1]).toEqual({ group: 'inputs', label: 'This template’s inputs', placeholders: [{ key: 'input.ref', label: 'Ref' }] });
  });
});
