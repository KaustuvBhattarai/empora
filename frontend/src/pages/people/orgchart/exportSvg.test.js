import { describe, expect, it } from 'vitest';
import { connectorPaths } from './connectors';
import { buildSvg, initials, xmlEscape } from './exportSvg';
import { makeFixture, makeOpenRoles } from './fixture';
import { layoutForest } from './layout';
import { buildTree, expandToLevel } from './tree';

const COLORS = {
  canvas: 'rgb(250, 250, 250)',
  surface: 'rgb(255, 255, 255)',
  line: 'rgb(230, 230, 230)',
  lineStrong: 'rgb(200, 200, 200)',
  text: 'rgb(20, 20, 20)',
  text2: 'rgb(90, 90, 90)',
  muted: 'rgb(130, 130, 130)',
  accent: 'rgb(0, 113, 227)',
};

/** Checks the markup is balanced: every element closed in order, nothing but entities after an ampersand. */
function expectWellFormed(svg) {
  const stack = [];
  const tags = /<(\/?)([A-Za-z][\w:-]*)((?:\s+[\w:-]+="[^"<>]*")*)\s*(\/?)>/g;
  let last = 0;
  let m;
  while ((m = tags.exec(svg))) {
    const between = svg.slice(last, m.index);
    expect(between).not.toMatch(/[<>]/);
    expect(between).not.toMatch(/&(?!(amp|lt|gt|quot|apos);)/);
    expect(m[3]).not.toMatch(/&(?!(amp|lt|gt|quot|apos);)/);
    last = tags.lastIndex;
    const [, close, name, , self] = m;
    if (self) continue;
    if (close) expect(stack.pop()).toBe(name);
    else stack.push(name);
  }
  expect(svg.slice(last)).toBe('');
  expect(stack).toEqual([]);
}

function render({ nodes, expanded, openRoles = [], avatars, title = 'Hulas · 28 people' }) {
  const tree = buildTree(nodes);
  const layout = layoutForest(tree, expanded ?? expandToLevel(tree, Infinity), { openRoles });
  const paths = connectorPaths(layout);
  const svg = buildSvg({ layout, paths, byId: tree.byId, openRoles, colors: COLORS, avatars, title });
  return { tree, layout, paths, svg };
}

describe('buildSvg', () => {
  it('builds a standalone, well-formed SVG with one card per drawn person or role', () => {
    const nodes = makeFixture(400, 4);
    const openRoles = makeOpenRoles(nodes, 6, 4);
    const { layout, paths, svg } = render({ nodes, openRoles });
    expect(svg.startsWith('<svg xmlns="http://www.w3.org/2000/svg"')).toBe(true);
    expectWellFormed(svg);
    expect(svg.match(/<g class="card"/g)).toHaveLength(layout.boxes.size);
    for (const key of layout.boxes.keys()) expect(svg).toContain(`data-id="${key}"`);
    expect(svg.match(/<path d="[^"]*" data-parent=/g)).toHaveLength(paths.length);
    expect(svg.match(/<g class="group"/g)?.length ?? 0).toBe(layout.groups.length);
    expect(svg).toContain('Open roles');
  });

  it('sizes the view box to the bounds plus padding and a title header', () => {
    const { layout, svg } = render({ nodes: [{ id: 'a', name_en: 'A' }] });
    const { w, h } = layout.bounds;
    expect(svg).toContain(`viewBox="-48 -120 ${w + 96} ${h + 96 + 72}"`);
    expect(svg).toContain(`width="${w + 96}"`);
    const bare = buildSvg({ layout, paths: [], byId: new Map(), colors: COLORS });
    expect(bare).toContain(`viewBox="-48 -48 ${w + 96} ${h + 96}"`);
    expect(bare).not.toContain('<title>');
  });

  it('escapes every piece of text', () => {
    const nodes = [
      { id: 'a', name_en: 'Tom <&> "Jerry"', designation: "O'Brien & Sons <CEO>", unit_name: 'R&D <lab>', manager_id: null },
      { id: 'b', name_en: '<script>alert(1)</script>', manager_id: 'a', temp_assignment: { kind: 'acting', label: 'A&B' } },
    ];
    const openRoles = [{ id: 'z', title: 'Chef <&>', unit_name: 'Kitchen & Bar', open: 2, anchor_id: 'b' }];
    const { svg } = render({ nodes, openRoles, title: 'Me & <you>' });
    expectWellFormed(svg);
    expect(svg).toContain('Tom &lt;&amp;&gt; &quot;Jerry&quot;');
    expect(svg).toContain('R&amp;D &lt;LAB&gt;');
    expect(svg).toContain('Me &amp; &lt;you&gt;');
    expect(svg).toContain('Acting · A&amp;B');
    expect(svg).toContain('Chef &lt;&amp;&gt;');
    expect(svg).not.toContain('<script>');
  });

  it('uses the colours given and the Inter font stack', () => {
    const { svg } = render({ nodes: makeFixture(30, 2) });
    for (const c of [COLORS.canvas, COLORS.surface, COLORS.line, COLORS.lineStrong, COLORS.text, COLORS.text2, COLORS.muted]) {
      expect(svg).toContain(`"${c}"`);
    }
    expect(svg).toContain('font-family="&apos;Inter Variable&apos;, Inter');
  });

  it('embeds data-URL avatars clipped to a circle, and draws initials otherwise', () => {
    const nodes = [
      { id: 'a', name_en: 'Sita Sharma', manager_id: null },
      { id: 'b', name_en: 'Ram', manager_id: 'a' },
      { id: 'c', name_en: 'Hari Prasad Dahal', manager_id: 'a' },
    ];
    const avatars = new Map([
      ['a', 'data:image/png;base64,AAAA'],
      ['c', 'https://example.com/me.png'],
    ]);
    const { svg } = render({ nodes, avatars });
    expectWellFormed(svg);
    expect(svg.match(/<image /g)).toHaveLength(1);
    expect(svg).toContain('href="data:image/png;base64,AAAA"');
    expect(svg).toContain('clip-path="url(#av0)"');
    expect(svg).toContain('<clipPath id="av0">');
    expect(svg).not.toContain('example.com');
    expect(svg).toContain('>R</text>');
    expect(svg).toContain('>HD</text>');
  });

  it('shortens text that would overflow a card', () => {
    const long = 'Bartholomew Maximilian Featherstonehaugh-Cholmondeley the Third';
    const { svg } = render({ nodes: [{ id: 'a', name_en: long, manager_id: null }] });
    expect(svg).not.toContain(long);
    expect(svg).toMatch(/Bartholomew[^<]*…</);
  });

  it('shows heads and acting roles as quiet tags', () => {
    const nodes = [
      { id: 'a', name_en: 'A', is_head: true, head_of: 'Finance', head_acting: true, manager_id: null },
      { id: 'b', name_en: 'B', manager_id: 'a', temp_assignment: { kind: 'deputation', label: 'Pokhara branch', until: null } },
    ];
    const { svg } = render({ nodes });
    expect(svg).toContain('Acting head · Finance');
    expect(svg).toContain('Deputation · Pokhara branch');
  });

  it('copes with an empty chart', () => {
    const { svg } = render({ nodes: [] });
    expectWellFormed(svg);
    expect(svg).not.toContain('class="card"');
  });
});

describe('text helpers', () => {
  it('escapes the five XML characters and drops characters XML forbids', () => {
    expect(xmlEscape(`<a href="x">&'</a>`)).toBe('&lt;a href=&quot;x&quot;&gt;&amp;&apos;&lt;/a&gt;');
    expect(xmlEscape(`a${String.fromCharCode(0)}b${String.fromCharCode(11)}c\td`)).toBe('abc\td');
    expect(xmlEscape(null)).toBe('');
    expect(xmlEscape('राम')).toBe('राम');
  });

  it('takes initials from the first and last word', () => {
    expect(initials('Sita Sharma')).toBe('SS');
    expect(initials('  ram  ')).toBe('R');
    expect(initials('')).toBe('?');
    expect(initials(null)).toBe('?');
    expect(initials('Ćaro Bina Zed')).toBe('ĆZ');
  });
});
