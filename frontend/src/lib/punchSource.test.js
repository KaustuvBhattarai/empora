import { describe, expect, it } from 'vitest';
import { punchSource } from './punchSource';

const env = (o = {}) => ({
  matchMedia: (q) => ({ matches: !!o.display && q.includes(o.display) }),
  navigator: { userAgent: o.ua ?? '', maxTouchPoints: o.touch ?? 0, standalone: o.standalone, userAgentData: o.uad },
});

describe('punchSource', () => {
  it('is web on a desktop browser', () => {
    expect(punchSource(env({ ua: 'Mozilla/5.0 (X11; Linux x86_64) Chrome/120' }))).toBe('web');
  });
  it('is mobile for the installed app', () => {
    expect(punchSource(env({ display: 'standalone' }))).toBe('mobile');
    expect(punchSource(env({ standalone: true }))).toBe('mobile');
  });
  it('is mobile on a phone browser', () => {
    expect(punchSource(env({ ua: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Mobile/15E148' }))).toBe('mobile');
    expect(punchSource(env({ uad: { mobile: true } }))).toBe('mobile');
  });
  it('trusts userAgentData on a desktop', () => {
    expect(punchSource(env({ ua: 'Android', uad: { mobile: false } }))).toBe('web');
  });
  it('treats a touch Mac as a tablet', () => {
    expect(punchSource(env({ ua: 'Macintosh', touch: 5 }))).toBe('mobile');
  });
  it('defaults to web without a window', () => {
    expect(punchSource(null)).toBe('web');
  });
});
