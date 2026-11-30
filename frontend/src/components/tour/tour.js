/**
 * The first-run tour of the app (components/tour/Tour.jsx): a few pointers to the basics on Home, the clock button
 * first, then where attendance, time off, pay, notifications and the profile live. Pure data and functions (no React),
 * unit-tested in tour.test.js; the component measures the page and draws the spotlight and the card.
 *
 * Every pointer is an element of Home's own frame, tagged `data-tour="…"`, so the tour never moves between pages. On a
 * phone the pages are tabs at the foot (components/nav/TabBar) and the rest is under Menu; on a larger screen they are
 * items of the sidebar (components/nav/Sidebar, `nav-<module id>`) and the account menu sits at its foot.
 */

/**
 * Ask the tour to start again from its first step (the account menu, Ask HR). Layout's Tour listens. Called as a click
 * handler, it passes on the control that was pressed, so focus can go back to it (or to its menu's button) afterwards.
 */
export const TOUR_START = 'hj:tour-start';

export function startTour(event) {
  if (typeof window === 'undefined') return;
  const from = typeof Element !== 'undefined' && event?.currentTarget instanceof Element ? event.currentTarget : null;
  window.dispatchEvent(new CustomEvent(TOUR_START, { detail: { from } }));
}

/** Set for this tab once the tour ended (or its record could not be saved), so it does not start again on its own. */
export const DISMISSED_KEY = 'hj-tour-dismissed';

export const dismissedKey = (userId) => `${DISMISSED_KEY}:${userId ?? ''}`;

/**
 * The steps in order. `path`: the page the step is about; a step is left out when this person cannot open it (a
 * module switched off, no employee record). `phone` / `desktop`: what differs between the two layouts; `target` is a
 * `data-tour` value.
 */
export const TOUR_STEPS = [
  {
    id: 'clock',
    target: 'clock',
    title: 'Clock in',
    phone: {
      body: 'Tap here when you start work, and again when you leave. Depending on your office, it may ask for your location or a quick photo.',
    },
    desktop: {
      body: 'Click here when you start work, and again when you leave. Depending on your office, it may ask for your location or a quick photo.',
    },
    prefer: ['bottom', 'top', 'right', 'left'],
  },
  {
    id: 'attendance',
    path: '/me/attendance',
    body: 'See your days here, and ask for a correction if you missed a punch.',
    phone: { target: 'tab-attendance', title: 'Attendance' },
    desktop: { target: 'nav-my-attendance', title: 'My attendance' },
  },
  {
    id: 'time-off',
    path: '/me/leave',
    title: 'Time off',
    body: 'Apply for leave and see how many days you have left.',
    phone: { target: 'tab-time-off' },
    desktop: { target: 'nav-time-off' },
  },
  {
    id: 'pay',
    path: '/me/payslips',
    body: 'Your payslips and tax details appear here once HR publishes them.',
    phone: { target: 'tab-pay', title: 'Pay' },
    desktop: { target: 'nav-my-pay', title: 'Payslips' },
  },
  {
    id: 'notifications',
    path: '/me/notifications',
    target: 'notifications',
    title: 'Notifications',
    body: 'The bell tells you when a request is approved or something needs you.',
    prefer: ['bottom', 'left', 'top', 'right'],
  },
  {
    id: 'profile',
    path: '/me/profile',
    phone: {
      target: 'tab-menu',
      title: 'Menu',
      body: "Your profile, documents and everything else are under Menu. That's all you need to start.",
    },
    desktop: {
      target: 'account',
      title: 'Your profile',
      body: "Your profile and documents are here. That's all you need to start, and you'll find the rest as you go.",
      // Without the Documents module there are no documents to point to.
      bodyWithoutDocuments: "Your profile is here. That's all you need to start, and you'll find the rest as you go.",
    },
  },
];

/** On a larger screen a card goes beside a sidebar item; on a phone it is always above or below its target. */
const SIDES_DESKTOP = ['right', 'bottom', 'top', 'left'];
const SIDES_PHONE = ['bottom', 'top'];

/** The CSS selector of a `data-tour` value. */
export const tourSelector = (target) => `[data-tour="${target}"]`;

/**
 * The steps for this layout and this person: each with its `selector`, `title`, `body` and the sides to try for the
 * card, without the steps whose page they cannot open (`canOpen(path)`, lib/useAccess).
 */
export function stepsFor({ phone, canOpen = () => true }) {
  const form = phone ? 'phone' : 'desktop';
  return TOUR_STEPS.filter((s) => !s.path || canOpen(s.path)).map((s) => {
    const v = { ...s, ...(s[form] ?? {}) };
    const body = v.bodyWithoutDocuments && !canOpen('/me/profile/documents') ? v.bodyWithoutDocuments : v.body;
    const sides = phone ? SIDES_PHONE : (v.prefer ?? SIDES_DESKTOP);
    return { id: v.id, selector: tourSelector(v.target), title: v.title, body, sides };
  });
}

/** The steps whose target is on the page now (`present(selector)`). The tour starts at the first of them. */
export function availableSteps(steps, present) {
  return steps.filter((s) => present(s.selector));
}

/** "Step 2 of 6". */
export const stepLabel = (index, count) => `Step ${index + 1} of ${count}`;

/**
 * Whether the tour should start by itself: on Home, for someone the server says has not seen it, once nothing else
 * has to happen first (a new password, two-step sign-in, the onboarding form, HR's sign-in notices) and it was not
 * already ended in this tab. A flag the server does not send counts as false.
 */
export function shouldAutoStart({ pathname, user, noticesOpen, dismissed }) {
  if (pathname !== '/' || !user || !user.mustSeeTour) return false;
  if (user.mustChangePassword || user.mustSetUpTwoFactor || user.mustCompleteOnboarding) return false;
  return !noticesOpen && !dismissed;
}

/** What a key does while the tour is open; null: the key is left alone. */
export function keyAction(key) {
  if (key === 'Escape' || key === 'Esc') return 'skip';
  if (key === 'ArrowRight' || key === 'Right') return 'next';
  if (key === 'ArrowLeft' || key === 'Left') return 'back';
  if (key === 'Enter') return 'next';
  return null;
}

const clamp = (v, lo, hi) => Math.max(lo, Math.min(v, Math.max(lo, hi)));

/**
 * The spotlight around a target: its box grown by `pad` on every side, with the target's corner radius grown by the
 * same amount (a round button stays round). `radius` is the target's own radius in px.
 */
export function spotlightBox(rect, { pad = 6, radius = 12 } = {}) {
  const width = rect.width + pad * 2;
  const height = rect.height + pad * 2;
  return {
    top: rect.top - pad,
    left: rect.left - pad,
    width,
    height,
    radius: Math.min(radius + pad, width / 2, height / 2),
  };
}

/**
 * Where the card goes, beside the spotlight `spot` ({ top, left, width, height }): the first of `sides` where the whole
 * card fits in the viewport (`view`: { width, height }) with `margin` to spare, `gap` away from the spotlight and
 * centred on it along the other axis (moved in so it stays on screen). When no side fits, the side with the most room
 * of the first two, and the card is kept on screen. Returns { top, left, side }.
 */
export function placeCard({ spot, card, view, sides = SIDES_DESKTOP, gap = 14, margin = 16 }) {
  const bottom = spot.top + spot.height;
  const right = spot.left + spot.width;
  const midX = spot.left + spot.width / 2;
  const midY = spot.top + spot.height / 2;
  const across = {
    x: clamp(midX - card.width / 2, margin, view.width - margin - card.width),
    y: clamp(midY - card.height / 2, margin, view.height - margin - card.height),
  };
  const at = {
    bottom: { top: bottom + gap, left: across.x },
    top: { top: spot.top - gap - card.height, left: across.x },
    right: { top: across.y, left: right + gap },
    left: { top: across.y, left: spot.left - gap - card.width },
  };
  const room = {
    bottom: view.height - margin - (bottom + gap),
    top: spot.top - gap - margin,
    right: view.width - margin - (right + gap),
    left: spot.left - gap - margin,
  };
  const need = { bottom: card.height, top: card.height, right: card.width, left: card.width };
  const fits = sides.find((s) => room[s] >= need[s]);
  const side = fits ?? sides.slice(0, 2).reduce((best, s) => (room[s] > room[best] ? s : best), sides[0]);
  const pos = at[side];
  return {
    side,
    top: Math.round(clamp(pos.top, margin, view.height - margin - card.height)),
    left: Math.round(clamp(pos.left, margin, view.width - margin - card.width)),
  };
}

/** The card's width: 320 px beside a target, the screen less its gutters (at most 400 px) on a phone. */
export function cardWidth({ phone, viewWidth, margin = 16 }) {
  return phone ? Math.min(400, Math.max(0, viewWidth - margin * 2)) : 320;
}
