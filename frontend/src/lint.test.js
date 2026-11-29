import { ESLint } from 'eslint';
import { describe, expect, it } from 'vitest';

/** The design rules in eslint.config.js catch drift where it is written (UX-017, UX-018). */
const eslint = new ESLint({ cwd: new URL('..', import.meta.url).pathname });
const rulesHit = async (code, filePath) => {
  const [result] = await eslint.lintText(code, { filePath });
  return result.messages.map((m) => m.message);
};

describe('design rules', () => {
  it('refuse hex colours and opacity in pages, not in the theme or components', async () => {
    const page = 'export const a = { color: "#0088FF", opacity: 0.5 };\n';
    const hits = await rulesHit(page, 'src/pages/x/Thing.jsx');
    expect(hits.some((m) => m.includes('theme colour'))).toBe(true);
    expect(hits.some((m) => m.includes('opacity'))).toBe(true);
    expect(await rulesHit(page, 'src/components/charts/palette.js')).toEqual([]);
  });

  it('refuse browser date inputs everywhere', async () => {
    const hits = await rulesHit('export const A = () => <input type="date" />;\n', 'src/components/A.jsx');
    expect(hits.some((m) => m.includes('DateField'))).toBe(true);
    expect(await rulesHit('export const A = () => <input type="time" />;\n', 'src/components/A.jsx')).toEqual([]);
  });

  it("refuse copies of Nepal's offset and the device's clock outside lib/format", async () => {
    const code = 'export const t = (d) => [new Date(d + 345 * 60_000), d.getHours(), `${d}T10:00+05:45`];\n';
    expect(await rulesHit(code, 'src/pages/x/T.jsx')).toHaveLength(3);
    expect(await rulesHit(code, 'src/lib/format.js')).toEqual([]);
  });
});
