import { describe, expect, it } from 'vitest';
import { ACCENTS, badgeForm, createHajiriTheme, cssVariablesResolver, DEFAULT_ACCENT } from './theme';

/** WCAG contrast ratio of two #RRGGBB colours. */
function contrast(a, b) {
  const lum = (hex) => {
    const [r, g, bl] = [1, 3, 5]
      .map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
      .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

const HUES = ['brand', 'blue', 'indigo', 'violet', 'grape', 'pink', 'red', 'orange', 'yellow', 'green', 'lime', 'teal', 'cyan'];

/** A colour the theme emits (#RRGGBB or rgba()) as it looks over an opaque #RRGGBB. */
function over(color, base) {
  if (color.startsWith('#')) return color;
  const [r, g, b, a] = color.match(/[\d.]+/g).map(Number);
  const under = [1, 3, 5].map((i) => parseInt(base.slice(i, i + 2), 16));
  return `#${[r, g, b]
    .map((c, i) =>
      Math.round(c * a + under[i] * (1 - a))
        .toString(16)
        .padStart(2, '0'),
    )
    .join('')}`;
}

/** Every surface text can sit on: card, page, band and hovered row; in dark also the pitch-black page. */
const SURFACES = {
  light: ['#FFFFFF', '#F2F2F7', '#F7F7FA'],
  dark: ['#2C2C2E', '#1C1C1E', '#323234', '#3A3A3C', '#000000'],
};
const CARD = { light: '#FFFFFF', dark: '#2C2C2E' };

describe('colour contrast of the theme', () => {
  for (const { value } of ACCENTS) {
    const t = createHajiriTheme(value);
    const vars = cssVariablesResolver(t);

    it(`${value}: white text on every filled colour reaches 4.5:1`, () => {
      for (const scheme of ['light', 'dark']) {
        for (const hue of HUES) {
          const filled = vars[scheme][`--mantine-color-${hue}-filled`];
          expect(contrast('#FFFFFF', filled), `${scheme} ${hue} ${filled}`).toBeGreaterThanOrEqual(4.5);
        }
      }
    });

    it(`${value}: coloured text reaches 4.5:1 on every surface of its scheme`, () => {
      for (const scheme of ['light', 'dark']) {
        const names = [
          ...HUES.map((hue) => `--mantine-color-${hue}-text`),
          '--mantine-color-anchor',
          '--mantine-color-error',
          '--hj-accent-text',
          '--hj-success-text',
          '--hj-warning-text',
          '--hj-danger-text',
          '--hj-info-text',
        ];
        for (const name of names) {
          for (const surface of SURFACES[scheme]) {
            expect(contrast(vars[scheme][name], surface), `${scheme} ${name} on ${surface}`).toBeGreaterThanOrEqual(4.5);
          }
        }
      }
    });

    it(`${value}: a tinted or outlined control keeps its text at 4.5:1, at rest and under the pointer`, () => {
      for (const scheme of ['light', 'dark']) {
        for (const hue of [...HUES, 'gray']) {
          const p = `--mantine-color-${hue}`;
          const text = vars[scheme][`${p}-light-color`];
          for (const surface of SURFACES[scheme]) {
            for (const tint of [vars[scheme][`${p}-light`], vars[scheme][`${p}-light-hover`]]) {
              expect(contrast(text, over(tint, surface)), `${scheme} ${hue} ${text} on ${tint} over ${surface}`).toBeGreaterThanOrEqual(
                4.5,
              );
            }
            if (hue === 'gray') continue;
            const outline = vars[scheme][`${p}-outline`];
            expect(
              contrast(outline, over(vars[scheme][`${p}-outline-hover`], surface)),
              `${scheme} ${hue} outline over ${surface}`,
            ).toBeGreaterThanOrEqual(4.5);
          }
        }
      }
    });

    it(`${value}: tertiary text and placeholders reach 4.5:1 on every surface and on a selected row (UX-009)`, () => {
      for (const scheme of ['light', 'dark']) {
        const selected = over(vars[scheme]['--hj-selected'], CARD[scheme]);
        for (const name of ['--hj-text-3', '--mantine-color-placeholder']) {
          for (const surface of [...SURFACES[scheme], selected]) {
            expect(contrast(vars[scheme][name], surface), `${scheme} ${name} on ${surface}`).toBeGreaterThanOrEqual(4.5);
          }
        }
        // Tertiary never stands out more than secondary text.
        expect(contrast(vars[scheme]['--hj-text-3'], CARD[scheme])).toBeLessThanOrEqual(
          contrast(vars[scheme]['--mantine-color-dimmed'], CARD[scheme]) + 1e-9,
        );
      }
    });

    it(`${value}: secondary text stays readable on a selected card and the count in a chosen chip on its circle`, () => {
      for (const scheme of ['light', 'dark']) {
        const selected = over(vars[scheme]['--hj-selected'], CARD[scheme]);
        expect(contrast(vars[scheme]['--mantine-color-dimmed'], selected), `${scheme} dimmed on ${selected}`).toBeGreaterThanOrEqual(4.5);
        expect(contrast(vars[scheme]['--mantine-color-text'], selected)).toBeGreaterThanOrEqual(7);
        // styles.css draws the count of a chosen chip in the accent's fill colour on a white circle.
        expect(contrast(vars[scheme]['--hj-accent-fill'], '#FFFFFF'), `${scheme} count`).toBeGreaterThanOrEqual(4.5);
      }
    });
  }

  it('keeps body and secondary text readable in both schemes', () => {
    const vars = cssVariablesResolver(createHajiriTheme(DEFAULT_ACCENT));
    for (const scheme of ['light', 'dark']) {
      for (const surface of SURFACES[scheme]) {
        expect(contrast(vars[scheme]['--mantine-color-text'], surface), `${scheme} text on ${surface}`).toBeGreaterThanOrEqual(7);
        expect(contrast(vars[scheme]['--mantine-color-dimmed'], surface), `${scheme} dimmed on ${surface}`).toBeGreaterThanOrEqual(4.5);
      }
      // Secondary text on a gray-filled control uses --hj-text-2: the fill sits on the card or on the page.
      for (const surface of SURFACES[scheme].slice(0, 2)) {
        const fill = over(vars[scheme]['--hj-fill'], surface);
        expect(contrast(vars[scheme]['--hj-text-2'], fill), `${scheme} text-2 on ${fill}`).toBeGreaterThanOrEqual(4.5);
      }
    }
  });

  it('draws control boundaries at 3:1 or more', () => {
    const vars = cssVariablesResolver(createHajiriTheme(DEFAULT_ACCENT));
    expect(contrast(vars.light['--hj-line-strong'], '#FFFFFF')).toBeGreaterThanOrEqual(3);
    expect(contrast(vars.dark['--hj-line-strong'], '#2C2C2E')).toBeGreaterThanOrEqual(3);
  });
});

describe('the form a tag takes', () => {
  it('draws a number as a count', () => {
    expect(badgeForm({ children: 7 })).toBe('count');
    expect(badgeForm({ children: '12', color: 'red' })).toBe('count');
    expect(badgeForm({ children: '99+' })).toBe('count');
    expect(badgeForm({ children: '3 days' })).not.toBe('count');
  });

  it('draws a gray tag as a neutral tag and a coloured one as a status', () => {
    expect(badgeForm({ children: 'Timesheet', color: 'gray' })).toBe('tag');
    expect(badgeForm({ children: 'Skill', color: 'gray.3' })).toBe('tag');
    expect(badgeForm({ children: 'Approved', color: 'green' })).toBe('status');
    expect(badgeForm({ children: 'Late', color: 'orange', variant: 'outline' })).toBe('status');
    // No colour is the accent: still a status, never a pill.
    expect(badgeForm({ children: 'New' })).toBe('status');
  });

  it('keeps a filled tag solid and lets a page pick the form', () => {
    expect(badgeForm({ children: 'Live', color: 'red', variant: 'filled' })).toBe('solid');
    expect(badgeForm({ children: 'Holiday', color: 'gray', 'data-form': 'status' })).toBe('status');
  });
});
