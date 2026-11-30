import { describe, expect, it } from 'vitest';
import {
  availableSteps,
  cardWidth,
  keyAction,
  placeCard,
  shouldAutoStart,
  spotlightBox,
  stepLabel,
  stepsFor,
  TOUR_STEPS,
  tourSelector,
} from './tour';

const ids = (steps) => steps.map((s) => s.id);
const everything = () => true;

describe('the steps', () => {
  it('starts at the clock button and ends at the profile, six steps in all', () => {
    expect(ids(stepsFor({ phone: false }))).toEqual(['clock', 'attendance', 'time-off', 'pay', 'notifications', 'profile']);
    expect(TOUR_STEPS).toHaveLength(6);
  });

  it('points at the sidebar and the account menu on a larger screen', () => {
    const s = stepsFor({ phone: false, canOpen: everything });
    expect(s.map((x) => x.selector)).toEqual([
      '[data-tour="clock"]',
      '[data-tour="nav-my-attendance"]',
      '[data-tour="nav-time-off"]',
      '[data-tour="nav-my-pay"]',
      '[data-tour="notifications"]',
      '[data-tour="account"]',
    ]);
    expect(s[1].title).toBe('My attendance');
    expect(s[3].title).toBe('Payslips');
    expect(s[0].body).toMatch(/^Click here/);
    expect(s[5].body).toMatch(/profile and documents are here/);
  });

  it('points at the tab bar and Menu on a phone, with the tab names', () => {
    const s = stepsFor({ phone: true, canOpen: everything });
    expect(s.map((x) => x.selector)).toEqual([
      '[data-tour="clock"]',
      '[data-tour="tab-attendance"]',
      '[data-tour="tab-time-off"]',
      '[data-tour="tab-pay"]',
      '[data-tour="notifications"]',
      '[data-tour="tab-menu"]',
    ]);
    expect(s.map((x) => x.title)).toEqual(['Clock in', 'Attendance', 'Time off', 'Pay', 'Notifications', 'Menu']);
    expect(s[0].body).toMatch(/^Tap here/);
    expect(s[5].body).toMatch(/under Menu/);
  });

  it('keeps every step short: a title and at most two sentences', () => {
    for (const phone of [true, false])
      for (const s of stepsFor({ phone })) {
        expect(s.title, s.id).toMatch(/^[A-Z][a-z]*( [a-z]+)*$/);
        const sentences = s.body.split(/(?<=[.?!])\s+/);
        expect(sentences.length, s.body).toBeLessThanOrEqual(2);
        expect(s.body).toMatch(/[.]$/);
      }
  });

  it('leaves out a step whose page this person cannot open', () => {
    const noPay = (p) => p !== '/me/payslips';
    expect(ids(stepsFor({ phone: false, canOpen: noPay }))).toEqual(['clock', 'attendance', 'time-off', 'notifications', 'profile']);
    const noEmployee = (p) => !['/me/attendance', '/me/leave', '/me/payslips'].includes(p);
    expect(ids(stepsFor({ phone: true, canOpen: noEmployee }))).toEqual(['clock', 'notifications', 'profile']);
  });

  it('does not mention documents when the Documents module is off', () => {
    const noDocs = (p) => p !== '/me/profile/documents';
    const last = stepsFor({ phone: false, canOpen: noDocs }).at(-1);
    expect(last.body).toMatch(/^Your profile is here\./);
    expect(last.body).not.toMatch(/documents/);
  });

  it('drops the steps whose target is not on the page, so a missing clock button starts at the next step', () => {
    const steps = stepsFor({ phone: false });
    const onPage = new Set([tourSelector('nav-time-off'), tourSelector('notifications'), tourSelector('account')]);
    expect(ids(availableSteps(steps, (sel) => onPage.has(sel)))).toEqual(['time-off', 'notifications', 'profile']);
    expect(availableSteps(steps, () => false)).toEqual([]);
  });

  it('counts the steps shown', () => {
    expect(stepLabel(1, 6)).toBe('Step 2 of 6');
    expect(stepLabel(0, 1)).toBe('Step 1 of 1');
  });
});

describe('when it starts by itself', () => {
  const user = { id: 'u1', employeeId: 'e1', mustSeeTour: true, mustChangePassword: false, mustSetUpTwoFactor: false };
  const base = { pathname: '/', user, noticesOpen: false, dismissed: false };

  it('starts on Home for someone who has not seen it', () => {
    expect(shouldAutoStart(base)).toBe(true);
  });

  it('waits for Home, the notices and anything that must happen first', () => {
    expect(shouldAutoStart({ ...base, pathname: '/me/leave' })).toBe(false);
    expect(shouldAutoStart({ ...base, noticesOpen: true })).toBe(false);
    expect(shouldAutoStart({ ...base, user: { ...user, mustChangePassword: true } })).toBe(false);
    expect(shouldAutoStart({ ...base, user: { ...user, mustSetUpTwoFactor: true } })).toBe(false);
    expect(shouldAutoStart({ ...base, user: { ...user, mustCompleteOnboarding: true } })).toBe(false);
  });

  it('does not start once seen, once ended in this tab, or without a user', () => {
    expect(shouldAutoStart({ ...base, user: { ...user, mustSeeTour: false } })).toBe(false);
    expect(shouldAutoStart({ ...base, dismissed: true })).toBe(false);
    expect(shouldAutoStart({ ...base, user: null })).toBe(false);
  });

  it('treats a flag the server does not send as false', () => {
    const { mustChangePassword, mustSetUpTwoFactor, ...bare } = user;
    expect(shouldAutoStart({ ...base, user: bare })).toBe(true);
    expect(shouldAutoStart({ ...base, user: { id: 'u2' } })).toBe(false);
  });
});

describe('keys', () => {
  it('skips with Esc, moves on with Enter and the right arrow, back with the left arrow', () => {
    expect(keyAction('Escape')).toBe('skip');
    expect(keyAction('Enter')).toBe('next');
    expect(keyAction('ArrowRight')).toBe('next');
    expect(keyAction('ArrowLeft')).toBe('back');
    expect(keyAction('Tab')).toBeNull();
    expect(keyAction('a')).toBeNull();
  });
});

describe('placing the spotlight and the card', () => {
  const desktop = { width: 1280, height: 800 };
  const phone = { width: 360, height: 740 };
  const card = { width: 320, height: 180 };
  const overlaps = (pos, size, spot) =>
    pos.left < spot.left + spot.width &&
    pos.left + size.width > spot.left &&
    pos.top < spot.top + spot.height &&
    pos.top + size.height > spot.top;

  it('grows the target by the padding and keeps a round button round', () => {
    expect(spotlightBox({ top: 100, left: 200, width: 156, height: 156 }, { pad: 6, radius: 78 })).toEqual({
      top: 94,
      left: 194,
      width: 168,
      height: 168,
      radius: 84,
    });
    expect(spotlightBox({ top: 10, left: 10, width: 200, height: 36 }, { pad: 4, radius: 11 }).radius).toBe(15);
  });

  it('puts the card beside a sidebar item, level with it', () => {
    const spot = { top: 300, left: 14, width: 250, height: 44 };
    const pos = placeCard({ spot, card, view: desktop, sides: ['right', 'bottom', 'top', 'left'] });
    expect(pos.side).toBe('right');
    expect(pos.left).toBe(14 + 250 + 14);
    expect(pos.top).toBe(Math.round(322 - 90));
  });

  it('keeps the card on screen beside the account row at the foot of the sidebar', () => {
    const spot = { top: 730, left: 14, width: 250, height: 54 };
    const pos = placeCard({ spot, card, view: desktop, sides: ['right', 'bottom', 'top', 'left'] });
    expect(pos.side).toBe('right');
    expect(pos.top + card.height).toBeLessThanOrEqual(desktop.height - 16);
  });

  it('puts the card under the bell in the top corner, inside the right edge', () => {
    const spot = { top: 12, left: 1220, width: 44, height: 44 };
    const pos = placeCard({ spot, card, view: desktop, sides: ['bottom', 'left', 'top', 'right'] });
    expect(pos.side).toBe('bottom');
    expect(pos.left + card.width).toBeLessThanOrEqual(desktop.width - 16);
    expect(overlaps(pos, card, spot)).toBe(false);
  });

  it('on a phone, puts the card above a tab and below the bell, never over them', () => {
    const w = cardWidth({ phone: true, viewWidth: phone.width });
    expect(w).toBe(328);
    const size = { width: w, height: 190 };
    const tab = { top: 668, left: 90, width: 76, height: 58 };
    const above = placeCard({ spot: tab, card: size, view: phone, sides: ['bottom', 'top'] });
    expect(above.side).toBe('top');
    expect(above.left).toBe(16);
    expect(overlaps(above, size, tab)).toBe(false);
    const bell = { top: 14, left: 270, width: 44, height: 44 };
    const below = placeCard({ spot: bell, card: size, view: phone, sides: ['bottom', 'top'] });
    expect(below.side).toBe('bottom');
    expect(overlaps(below, size, bell)).toBe(false);
  });

  it('on a phone, puts the card under the clock button when there is room, else above it', () => {
    const size = { width: 328, height: 190 };
    const high = { top: 160, left: 96, width: 168, height: 168 };
    expect(placeCard({ spot: high, card: size, view: phone, sides: ['bottom', 'top'] }).side).toBe('bottom');
    const low = { top: 480, left: 96, width: 168, height: 168 };
    const pos = placeCard({ spot: low, card: size, view: phone, sides: ['bottom', 'top'] });
    expect(pos.side).toBe('top');
    expect(overlaps(pos, size, low)).toBe(false);
  });

  it('when no side fits, takes the roomier of the first two and stays on screen', () => {
    const tiny = { width: 360, height: 400 };
    const spot = { top: 120, left: 100, width: 160, height: 160 };
    const pos = placeCard({ spot, card: { width: 328, height: 190 }, view: tiny, sides: ['bottom', 'top'] });
    expect(pos.side).toBe('bottom');
    expect(pos.top).toBeGreaterThanOrEqual(16);
    expect(pos.top + 190).toBeLessThanOrEqual(400 - 16);
  });

  it('is 320 px wide beside a target and fits a narrow phone with its gutters', () => {
    expect(cardWidth({ phone: false, viewWidth: 1280 })).toBe(320);
    expect(cardWidth({ phone: true, viewWidth: 320 })).toBe(288);
    expect(cardWidth({ phone: true, viewWidth: 700 })).toBe(400);
  });
});
