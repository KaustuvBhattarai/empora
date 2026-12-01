import { describe, expect, it } from 'vitest';
import {
  assignComposed,
  chipHtml,
  chipsToTokens,
  composeBody,
  countToFill,
  draftKey,
  addInput,
  dateLabel,
  fieldType,
  initials,
  inputKey,
  isEmployeeDetail,
  switchDateType,
  LOGO_KEY,
  ownParagraph,
  pictureHtml,
  textHtml,
  isolatePlaces,
  loadDraft,
  missingDetails,
  placementsFromPlaces,
  resolveChip,
  saveDraft,
  shortLabel,
  toFill,
  tokenKeys,
  tokensToChips,
} from './compose';

describe('token chips', () => {
  it('turn plain tokens in text into chips, and back', () => {
    const html = '<p style="color:#123456">Dear {{ employee.name }}, salary {{input.salary}}</p><p>{{sign.recipient}}</p>';
    const chips = tokensToChips(html, (k) => (k === 'employee.name' ? 'Employee <name>' : k));
    expect(chips).toContain('data-token="employee.name" data-kind="detail" contenteditable="false">Employee &lt;name&gt;</span>');
    expect(chips).toContain('data-kind="input"');
    expect(chips).toContain('data-kind="place"');
    expect(chipsToTokens(chips)).toBe('<p style="color:#123456">Dear {{employee.name}}, salary {{input.salary}}</p><p>{{sign.recipient}}</p>');
  });

  it('drop whatever the browser put inside a chip, and never touch tokens in tags', () => {
    const html = `<p>${chipHtml('company.name', 'Company')}x</p>`.replace('>Company<', '><span style="font-weight:700">Company</span><');
    expect(chipsToTokens(html)).toBe('<p>{{company.name}}x</p>');
    expect(tokensToChips('<img alt="{{a.b}}">')).toBe('<img alt="{{a.b}}">');
    expect(tokensToChips(tokensToChips('<p>{{a.b}}</p>'))).toBe(tokensToChips('<p>{{a.b}}</p>'));
    expect(tokenKeys(`<p>{{a.b}} ${chipHtml('c.d', 'C')} {{a.b}}</p>`)).toEqual(['a.b', 'c.d']);
  });
});

describe('places to sign', () => {
  it('stand alone in their own paragraph, keeping alignment and formatting', () => {
    expect(isolatePlaces('<p>{{sign.company}}</p>')).toBe('<p>{{sign.company}}</p>');
    expect(isolatePlaces('<p style="text-align:center">Signed: <b>{{sign.company}} on</b></p>')).toBe(
      '<p style="text-align:center">Signed: <b></b></p><p style="text-align:center">{{sign.company}}</p><p style="text-align:center"><b> on</b></p>',
    );
    expect(isolatePlaces('<p>{{sign.recipient}} {{date.recipient}}</p>')).toBe('<p>{{sign.recipient}}</p><p>{{date.recipient}}</p>');
  });

  it('go into a paragraph of their own inside a cell or at the top level, and leave other tokens alone', () => {
    expect(isolatePlaces('<td>Name: {{name.recipient}}</td>')).toBe('<td>Name: <p>{{name.recipient}}</p></td>');
    expect(isolatePlaces('{{initials.recipient}}')).toBe('<p>{{initials.recipient}}</p>');
    expect(isolatePlaces('<p>Hi {{employee.name}} {{initials.company}}</p>')).toBe('<p>Hi {{employee.name}} {{initials.company}}</p>');
  });

  it('become each signer’s fields, replaced when composed again', () => {
    const placed = placementsFromPlaces([
      { who: 'company', kind: 'signature', page: 0, x: 0.1, y: 0.8, w: 0.3, h: 0.05 },
      { who: 'recipient', kind: 'date', page: 1, x: 0.98, y: 0.5, w: 0.2, h: 0.02 },
      { who: 'nobody', kind: 'signature', page: 0, x: 0, y: 0, w: 0.1, h: 0.1 },
    ]);
    expect(placed.company).toEqual([{ page: 0, kind: 'signature', x: 0.1, y: 0.8, w: 0.3, h: 0.05, composed: 'company' }]);
    expect(placed.recipient[0]).toMatchObject({ page: 1, kind: 'date', x: 0.8, composed: 'recipient' });

    const who = { recipient: { employeeId: 'e1', name: 'Asha' }, company: null };
    let signers = assignComposed([], placed, who);
    expect(signers).toEqual([{ employeeId: 'e1', name: 'Asha', placements: placed.recipient, addedFor: 'recipient' }]);
    signers = assignComposed(signers, placed, { ...who, company: { employeeId: 'e2', name: 'Ram' } });
    expect(signers.map((s) => [s.employeeId, s.placements.length])).toEqual([
      ['e1', 1],
      ['e2', 1],
    ]);
    // A different company signatory: the one added before goes, a manual field stays with its signer.
    signers[0].placements.push({ page: 0, kind: 'text', x: 0, y: 0, w: 0.1, h: 0.1 });
    signers = assignComposed(signers, placed, { ...who, company: { employeeId: 'e3', name: 'Sita' } });
    expect(signers.map((s) => [s.employeeId, s.placements.length])).toEqual([
      ['e1', 2],
      ['e3', 1],
    ]);
  });
});

describe('the request body and the draft', () => {
  it('sends plain tokens, known keys only, and never an SVG logo', () => {
    const b = composeBody({
      title: ' Offer ',
      body: `<p>Hi ${chipHtml('employee.name', 'Name')}: ${chipHtml('sign.recipient', 'Sign')}</p>`,
      inputs: [{ key: 'salary', label: 'Salary', type: 'number', required: true, default: '' }, { key: 'x', label: ' ' }],
      values: { salary: 5000, department: 'Finance', 'employee.permanent_address': ' ', 'Bad key': 'x' },
      letterhead: { show: true, logo: 'data:image/svg+xml;base64,AAA', name: '', lines: ['a', ' ', 'b'], accent: 'red' },
      employeeId: 'e1',
      recipient: 'external',
      sampleId: 'offer',
    });
    expect(b).toEqual({
      title: 'Offer',
      body: '<p>Hi {{employee.name}}: </p><p>{{sign.recipient}}</p>',
      pageSize: 'A4',
      inputs: [{ key: 'salary', label: 'Salary', type: 'number', required: true }],
      values: { salary: '5000', department: 'Finance' },
      letterhead: { show: true, logo: '', name: null, lines: ['a', 'b'], accent: null },
      sampleId: 'offer',
    });
  });

  it('reads the missing details header, with the key each value goes under', () => {
    expect(missingDetails('[{"key":"department","label":"Department"},{"key":"input.monthly_salary","label":"monthly salary"}]')).toEqual([
      { key: 'department', label: 'Department', valueKey: 'department' },
      { key: 'input.monthly_salary', label: 'monthly salary', valueKey: 'monthly_salary' },
    ]);
    expect(missingDetails(null)).toEqual([]);
    expect(missingDetails('nope')).toEqual([]);
  });

  it('makes blank keys from labels, unique', () => {
    expect(inputKey('Monthly salary (NPR)')).toBe('monthly_salary_npr');
    expect(inputKey('Monthly salary', ['monthly_salary'])).toBe('monthly_salary_2');
    expect(inputKey('  ')).toBe('blank');
  });

  it('keeps the draft without a big logo, and survives a broken store', () => {
    const mem = new Map();
    const storage = { getItem: (k) => mem.get(k) ?? null, setItem: (k, v) => mem.set(k, v), removeItem: (k) => mem.delete(k) };
    const doc = { title: 'T', body: '<p>x</p>', letterhead: { logo: 'x'.repeat(300_000), name: 'Co' } };
    expect(saveDraft(draftKey('u1'), doc, storage)).toBe(true);
    const back = loadDraft(draftKey('u1'), storage);
    expect(back).toMatchObject({ title: 'T', body: '<p>x</p>', letterhead: { name: 'Co', logoDropped: true } });
    expect(back.letterhead.logo).toBeUndefined();
    const broken = { getItem: () => '{bad', setItem: () => { throw new Error('full'); } };
    expect(saveDraft('k', doc, broken)).toBe(false);
    expect(loadDraft('k', broken)).toBeNull();
  });
});

describe('chip display', () => {
  it('gives long labels a short name, and places to sign say who and what', () => {
    expect(shortLabel('employee.title', 'Mr. / Ms. (from gender)')).toBe('Mr./Ms.');
    expect(shortLabel('ref_no', 'Letter reference number')).toBe('Ref no.');
    expect(shortLabel('salary.gross', 'Monthly salary (NPR)')).toBe('Salary');
    expect(shortLabel('join_date', 'Joining date (BS)')).toBe('Joining date');
    expect(shortLabel('event.reason', 'Event reason')).toBe('Event reason');
    expect(shortLabel('input.notice', 'Notice period (in days)')).toBe('Notice period');
    expect(shortLabel('input.x', 'A very long label that keeps going on')).toBe('A very long label tha…');
    expect(shortLabel('sign.recipient', 'Signature (recipient)')).toBe('Recipient signs');
    expect(shortLabel('date.company', 'Date (company)')).toBe('Company date');
  });

  it('shows a value the workspace knows, else the short label, with the full label as the tooltip', () => {
    const ctx = {
      labels: { 'employee.name': 'Employee full name', 'input.salary': 'Monthly salary', department: 'Department' },
      inputs: [{ key: 'salary', label: 'Monthly salary' }, { key: 'start', label: 'Start', default: '2083-01-01' }],
      values: { salary: '', department: 'Finance' },
      employee: { name: 'Sita Sharma', code: 'E-7' },
      company: { name: 'Acme' },
    };
    expect(resolveChip('employee.name', ctx)).toEqual({
      text: 'Sita Sharma',
      title: 'Employee full name ({{employee.name}})',
      known: true,
      state: 'filled',
    });
    expect(resolveChip('employee.first_name', ctx).text).toBe('Sita');
    expect(resolveChip('employee.code', ctx).text).toBe('E-7');
    expect(resolveChip('company.name', ctx).text).toBe('Acme');
    expect(resolveChip('department', ctx)).toMatchObject({ text: 'Finance', known: true });
    expect(resolveChip('input.salary', ctx)).toEqual({
      text: 'Monthly salary',
      title: 'Monthly salary ({{input.salary}})',
      known: false,
      state: 'missing',
    });
    expect(resolveChip('input.start', ctx)).toMatchObject({ text: '2083-01-01', known: true });
    expect(resolveChip('employee.name', {})).toMatchObject({ text: 'Name', known: false });
    expect(resolveChip('sign.recipient', ctx)).toMatchObject({ text: 'Recipient signs', known: false });
  });

  it('never changes what is sent: a chip showing a value still serialises to its token', () => {
    const shown = chipHtml('employee.name', { text: 'Sita "S" <Sharma>', title: 'Employee full name', known: true });
    expect(shown).toContain('data-known="1"');
    expect(shown).toContain('title="Employee full name"');
    expect(shown).toContain('>Sita &quot;S&quot; &lt;Sharma&gt;</span>');
    const place = chipHtml('sign.recipient', { text: 'Recipient signs' });
    expect(place).toContain('data-place="sign"');
    const html = `<p>Dear ${shown}, ${chipHtml('input.salary', 'Salary')}</p><p>${place}</p>`;
    expect(chipsToTokens(html)).toBe('<p>Dear {{employee.name}}, {{input.salary}}</p><p>{{sign.recipient}}</p>');
    const plain = `<p>Dear ${chipHtml('employee.name', 'Name')}</p>`;
    expect(composeBody({ body: html }).body).toBe(composeBody({ body: html.replace(shown, chipHtml('employee.name', 'Name')) }).body);
    expect(chipsToTokens(tokensToChips(plain, (k) => resolveChip(k, { employee: { name: 'Sita' } })))).toBe('<p>Dear {{employee.name}}</p>');
  });

  it('counts the required details still to fill in', () => {
    const doc = {
      inputs: [
        { key: 'salary', label: 'Salary', required: true },
        { key: 'note', label: 'Note', required: false },
        { key: 'start', label: 'Start', default: '2083-01-01' },
      ],
      values: { department: 'Finance' },
    };
    const missing = [
      { key: 'input.salary', valueKey: 'salary' },
      { key: 'department', valueKey: 'department' },
      { key: 'employee.permanent_address', valueKey: 'employee.permanent_address' },
    ];
    expect(countToFill(doc, missing)).toBe(2);
    expect(countToFill({ ...doc, values: { ...doc.values, salary: '5000' } }, missing)).toBe(1);
    expect(countToFill(null)).toBe(0);
    expect(toFill(doc, missing)).toEqual([
      { key: 'input.salary', valueKey: 'salary', label: 'Salary' },
      { key: 'employee.permanent_address', valueKey: 'employee.permanent_address', label: 'employee.permanent_address' },
    ]);
  });

  it('colours chips by state: filled, missing, optional, place, or filled in by Empora', () => {
    const ctx = {
      inputs: [
        { key: 'salary', label: 'Salary', required: true },
        { key: 'note', label: 'Note', required: false },
        { key: 'bonus', label: 'Bonus' },
      ],
      values: { bonus: '100', 'company.pan': '' },
      employee: { name: 'Sita' },
      missing: ['company.pan', 'input.salary'],
    };
    const state = (k) => resolveChip(k, ctx).state;
    expect(state('employee.name')).toBe('filled');
    expect(state('input.bonus')).toBe('filled');
    expect(state('input.salary')).toBe('missing');
    expect(state('company.pan')).toBe('missing');
    expect(state('input.note')).toBe('optional');
    expect(state('sign.recipient')).toBe('place');
    expect(state('date.company')).toBe('place');
    expect(state('designation')).toBe('auto');
    expect(resolveChip('company.pan', { ...ctx, values: { 'company.pan': '123' } }).state).toBe('filled');
    // The state never reaches the server.
    const chip = chipHtml('input.salary', resolveChip('input.salary', ctx));
    expect(chip).toContain('data-state="missing"');
    expect(chipsToTokens(`<p>${chip}</p>`)).toBe('<p>{{input.salary}}</p>');
  });
});

describe('the company logo', () => {
  const PNG = 'data:image/png;base64,iVBORw0KGgo=';
  it('is a picture chip: shown when there is a logo, grey "Logo" when not, never missing', () => {
    expect(resolveChip(LOGO_KEY, { logo: true })).toMatchObject({ text: 'Logo', state: 'auto', logo: true });
    expect(resolveChip(LOGO_KEY, { logo: false })).toMatchObject({ text: 'Logo', state: 'optional', logo: false });
    expect(resolveChip(LOGO_KEY, { missing: [LOGO_KEY] }).state).toBe('optional');
    expect(ownParagraph(LOGO_KEY)).toBe(true);
    expect(ownParagraph('company.name')).toBe(false);
    const chip = chipHtml(LOGO_KEY, resolveChip(LOGO_KEY, { logo: true }));
    expect(chip).toContain('data-logo="1"');
    expect(chipsToTokens(`<p style="text-align:center">${chip}</p>`)).toBe('<p style="text-align:center">{{company.logo}}</p>');
    expect(composeBody({ body: `<p>${chip}</p>` }).body).toBe('<p>{{company.logo}}</p>');
  });

  it('can be replaced by a picture or typed text', () => {
    expect(pictureHtml(PNG, 900)).toBe(`<img src="${PNG}" alt="" style="width:600px">`);
    expect(pictureHtml(PNG, 120)).toBe(`<img src="${PNG}" alt="" style="width:120px">`);
    expect(pictureHtml('data:image/svg+xml;base64,AAA', 100)).toBe('');
    expect(pictureHtml('javascript:alert(1)', 100)).toBe('');
    expect(pictureHtml(`${PNG}" onerror="x`, 100)).toBe('');
    expect(textHtml('  Acme <Ltd>  &  co ')).toBe('Acme &lt;Ltd&gt; &amp; co');
  });
});

describe('typed fields (Add field)', () => {
  it('makes a blank from a label, its key unique and a-z0-9_ only', () => {
    let doc = { inputs: [{ key: 'start_date', label: 'Start date' }], values: {} };
    let key;
    [doc, key] = addInput(doc, 'Start date', 'bs_date');
    expect(key).toBe('input.start_date_2');
    expect(doc.inputs[1]).toEqual({ key: 'start_date_2', label: 'Start date', type: 'bs_date', required: true, custom: true });
    [doc, key] = addInput(doc, '  Salary (NPR) / month!  ', 'number');
    expect(key).toBe('input.salary_npr_month');
    expect(key.slice(6)).toMatch(/^[a-z0-9_]+$/);
    [doc, key] = addInput(doc, 'नाम', 'weird');
    expect(key).toBe('input.blank');
    expect(doc.inputs.at(-1).type).toBe('short_text');
    expect(composeBody(doc).inputs.map((i) => i.type)).toEqual(['short_text', 'bs_date', 'number', 'short_text']);
  });

  it('shows a date in its calendar, as the PDF prints it', () => {
    expect(dateLabel('2026-12-01', 'date')).toBe('1 December 2026');
    expect(dateLabel('2026-12-01', 'bs_date')).toBe('15 Mangsir 2083');
    expect(dateLabel('not a date', 'bs_date')).toBe('not a date');
    const ctx = { inputs: [{ key: 'd', label: 'Start', type: 'bs_date' }], values: { d: '2026-12-01' } };
    expect(resolveChip('input.d', ctx)).toMatchObject({ text: '15 Mangsir 2083', state: 'filled' });
    expect(resolveChip('input.d', { ...ctx, inputs: [{ key: 'd', label: 'Start', type: 'date' }] }).text).toBe('1 December 2026');
  });

  it('switches a date between AD and BS keeping its value', () => {
    const doc = { inputs: [{ key: 'd', label: 'D', type: 'date' }, { key: 't', label: 'T', type: 'short_text' }], values: { d: '2026-12-01' } };
    const bs = switchDateType(doc, 'd');
    expect(bs.inputs[0].type).toBe('bs_date');
    expect(bs.values).toBe(doc.values);
    expect(composeBody(bs).values).toEqual({ d: '2026-12-01' });
    expect(switchDateType(bs, 'd').inputs[0].type).toBe('date');
    expect(switchDateType(doc, 't').inputs[1].type).toBe('short_text');
  });
});

describe('details from the employee', () => {
  it('knows which details the chosen employee fills in', () => {
    const groupOf = { designation: 'job', join_date: 'dates', today: 'dates', 'salary.gross': 'pay', 'company.name': 'company', ref_no: 'letter', 'event.name': 'event' };
    for (const k of ['employee.name', 'employee.permanent_address', 'designation', 'join_date', 'salary.gross', 'manager.name', 'department'])
      expect(isEmployeeDetail(k, groupOf)).toBe(true);
    for (const k of ['today', 'today_ad', 'fiscal_year', 'company.name', 'ref_no', 'event.name', 'input.salary', 'sign.recipient', 'company.logo'])
      expect(isEmployeeDetail(k, groupOf)).toBe(false);
    expect(isEmployeeDetail('employee.code')).toBe(true);
    expect(isEmployeeDetail('probation_end_ad')).toBe(true);
  });

  it('makes initials for the chosen person', () => {
    expect(initials('Sita Kumari Sharma')).toBe('SS');
    expect(initials('ram')).toBe('R');
    expect(initials('  ')).toBe('?');
  });
});

describe('the control for each value', () => {
  const types = { join_date: 'bs_date', join_date_ad: 'date', 'employee.name': 'text', today: 'bs_date' };
  const inputs = [
    { key: 'start', type: 'date' },
    { key: 'end', type: 'bs_date' },
    { key: 'note', type: 'long_text' },
    { key: 'odd', type: 'weird' },
  ];
  it('picks a date picker for date details and date blanks, text otherwise', () => {
    expect(fieldType('join_date', { types })).toBe('bs_date');
    expect(fieldType('join_date_ad', { types })).toBe('date');
    expect(fieldType('employee.name', { types })).toBe('detail');
    expect(fieldType('department', { types })).toBe('detail');
    expect(fieldType('input.start', { inputs })).toBe('date');
    expect(fieldType('input.end', { inputs })).toBe('bs_date');
    expect(fieldType('input.note', { inputs })).toBe('long_text');
    expect(fieldType('input.odd', { inputs })).toBe('short_text');
    expect(fieldType('input.gone', { inputs })).toBe('short_text');
  });

  it('shows a typed date detail in its calendar, and sends the AD date', () => {
    const ctx = { types, values: { join_date: '2026-12-01', join_date_ad: '2026-12-01' } };
    expect(resolveChip('join_date', ctx)).toMatchObject({ text: '15 Mangsir 2083', state: 'filled' });
    expect(resolveChip('join_date_ad', ctx).text).toBe('1 December 2026');
    expect(composeBody({ body: '', values: ctx.values }).values).toEqual({ join_date: '2026-12-01', join_date_ad: '2026-12-01' });
  });
});
