import { describe, expect, it } from 'vitest';
import samples from './__fixtures__/samples.json';
import { chipsToTokens, composeBody, isolatePlaces, missingDetails, resolveChip, tokenKeys, tokensToChips, TOKEN_RE, toFill } from './compose';

/* Real sample bodies (server/empora/esign/samples.py) through what the workspace does when one is opened. */
const docOf = (s) => {
  const inputs = (s?.inputs ?? []).map((i) => ({ ...i }));
  return {
    sampleId: s?.id ?? null,
    recipient: s?.recipient ?? 'employee',
    title: s?.title ?? 'Untitled document',
    body: s?.body ?? '<p><br></p>',
    inputs,
    values: Object.fromEntries(inputs.filter((i) => i.default).map((i) => [i.key, String(i.default)])),
    letterhead: { show: true, logo: '', name: 'Acme', lines: [], accent: '' },
    pageSize: 'A4',
  };
};

describe('opening a sample in the editor', () => {
  it.each([...samples.map((s) => [s.id, s]), ['blank', null]])('%s: becomes chips and back without changing a token', (_id, s) => {
    const doc = docOf(s);
    const fills = toFill(doc, missingDetails('[{"key":"company.pan","label":"Company PAN"}]'));
    const ctx = { labels: {}, values: doc.values, inputs: doc.inputs, employee: { name: 'Sita Sharma', code: 'E1' }, company: { name: 'Acme' }, missing: fills.map((f) => f.key) };
    const chips = tokensToChips(doc.body, (k) => resolveChip(k, ctx));
    const plain = doc.body.replace(TOKEN_RE, (_, k) => `{{${k}}}`);
    expect(chipsToTokens(chips)).toBe(plain);
    expect(tokenKeys(chips)).toEqual(tokenKeys(doc.body));
    // Switching samples: a body that already has chips loads the same.
    expect(tokensToChips(chips, (k) => resolveChip(k, ctx))).toBe(chips);
    const body = composeBody({ ...doc, body: chips });
    expect(body.body).toBe(isolatePlaces(plain));
    for (const k of tokenKeys(doc.body)) expect(['place', 'filled', 'missing', 'optional', 'auto']).toContain(resolveChip(k, ctx).state);
  });

  it('has the four samples the user opened', () => {
    expect(samples.map((s) => s.id).sort()).toEqual(['appointment-letter', 'mutual-nda', 'offer-letter', 'statement-of-work']);
  });
});
