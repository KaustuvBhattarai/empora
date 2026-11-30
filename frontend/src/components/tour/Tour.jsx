import { Button, FocusTrap, Portal } from '@mantine/core';
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { tour as tourApi } from '../../api/tour';
import { useAuth } from '../../auth/AuthProvider';
import { useFeatures } from '../../lib/features';
import { useCanOpen } from '../../lib/useAccess';
import {
  availableSteps,
  cardWidth,
  dismissedKey,
  keyAction,
  placeCard,
  shouldAutoStart,
  spotlightBox,
  stepLabel,
  stepsFor,
  TOUR_START,
} from './tour';

/** How long to wait for Home's clock button (it shows once today's punches load) before starting without it. */
const WAIT_MS = 4000;
const PAD = 6;
/** Room the toolbar and the phone's tab bar take, so a target is scrolled clear of them. */
const CLEAR_TOP = 72;
const CLEAR_BOTTOM_PHONE = 100;

function shown(el) {
  if (!el.isConnected || el.closest('[hidden], [aria-hidden="true"]')) return false;
  const r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0 && window.getComputedStyle(el).visibility !== 'hidden';
}

/** The first element on the page for a selector that is actually shown (the phone menu drawer may hold a copy). */
function findTarget(selector) {
  if (!selector || typeof document === 'undefined') return null;
  return Array.from(document.querySelectorAll(selector)).find(shown) ?? null;
}

/** The target's own corner radius in px (a percentage is of its shorter side, so a round button stays round). */
function radiusOf(el, rect) {
  const v = window.getComputedStyle(el).borderTopLeftRadius || '0';
  const n = parseFloat(v) || 0;
  return v.trim().endsWith('%') ? (n / 100) * Math.min(rect.width, rect.height) : n;
}

/**
 * Where focus should go back to for an element that had it: an element inside a menu (it goes away as the menu closes)
 * stands for the button that opened the menu (Mantine names it in the menu's aria-labelledby).
 */
function focusHomeOf(el) {
  const menu = el?.closest?.('[data-menu-dropdown], [role="menu"]');
  const id = menu?.getAttribute('aria-labelledby');
  return (id && document.getElementById(id)) || el;
}

const reducedMotion = () => !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

function readDismissed(userId) {
  try {
    return window.sessionStorage.getItem(dismissedKey(userId)) === '1';
  } catch {
    return false;
  }
}

function writeDismissed(userId) {
  try {
    window.sessionStorage.setItem(dismissedKey(userId), '1');
  } catch {
    /* storage blocked: the in-memory flag still keeps it from starting again on this page */
  }
}

/**
 * The first-run tour (lib: ./tour.js): a few pointers to the basics on Home, one at a time, each a spotlight on the
 * thing itself (the clock button, the menu items, the bell, the account) and a card beside it. Mounted once in Layout.
 *
 * It starts by itself on Home for someone the server says has not seen it (`user.mustSeeTour`), once the password, the
 * two-step setup, the onboarding form and HR's sign-in notices are out of the way (`noticesOpen` from PopupNotices).
 * "Take the tour again" (startTour) runs it from the first step whatever the flag says, going to Home first. Done or
 * Skip tour records it (POST /auth/me/tour) and reloads the user; if that fails it is still closed and does not start
 * again in this tab.
 *
 * The page underneath does not respond while the tour is open; focus stays in the card and goes back where it was
 * afterwards. Esc skips, Enter and → go on, ← goes back. The spotlight follows its target as the page scrolls, resizes,
 * turns or reflows (checked every frame while open), and nothing moves under reduced motion.
 */
export function Tour({ phone, noticesOpen }) {
  const { user, refresh } = useAuth();
  const { loaded: featuresLoaded } = useFeatures();
  const canOpen = useCanOpen();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  // A run asked for and not started yet: 'auto' (first sign-in) or 'replay' (the menu).
  const [request, setRequest] = useState(null);
  // The open tour: the ids of the steps shown, the current one, and whether to record how it ended.
  const [run, setRun] = useState(null);
  const [geom, setGeom] = useState(null);
  const ended = useRef(false);
  const cardRef = useRef(null);
  // Where focus goes back to afterwards: where it was when the tour opened, or where something tried to send it since.
  const returnRef = useRef(null);
  // The control "Take the tour again" was pressed on (or its menu's button): the fallback when that place has gone.
  const originRef = useRef(null);
  const titleId = useId();
  const bodyId = useId();

  const pathRef = useRef(pathname);
  pathRef.current = pathname;
  const runRef = useRef(run);
  runRef.current = run;

  const steps = run ? stepsFor({ phone, canOpen }).filter((s) => run.ids.includes(s.id)) : [];
  const index = run ? Math.min(run.index, Math.max(0, steps.length - 1)) : 0;
  const step = steps[index] ?? null;
  const last = index >= steps.length - 1;
  const stepRef = useRef(step);
  stepRef.current = step;
  const countRef = useRef(steps.length);
  countRef.current = steps.length;

  // First sign-in: ask for a run once everything before it is done.
  useEffect(() => {
    if (run || request || ended.current || !featuresLoaded) return;
    if (shouldAutoStart({ pathname, user, noticesOpen, dismissed: readDismissed(user?.id) })) setRequest('auto');
  }, [pathname, user, noticesOpen, featuresLoaded, run, request]);

  // "Take the tour again": from the first step, on Home.
  useEffect(() => {
    const onStart = (e) => {
      originRef.current = focusHomeOf(e.detail?.from ?? null);
      returnRef.current = originRef.current;
      setRun(null);
      setGeom(null);
      setRequest('replay');
      if (pathRef.current !== '/') navigate('/');
    };
    window.addEventListener(TOUR_START, onStart);
    return () => window.removeEventListener(TOUR_START, onStart);
  }, [navigate]);

  // Wait on Home for the clock button (or WAIT_MS), then start at the first step whose target is on the page.
  useEffect(() => {
    if (!request || run || pathname !== '/' || noticesOpen || !featuresLoaded) return undefined;
    const all = stepsFor({ phone, canOpen });
    const clock = all.find((s) => s.id === 'clock');
    const since = performance.now();
    let frame = 0;
    const look = () => {
      if (!(clock && findTarget(clock.selector)) && performance.now() - since < WAIT_MS) {
        frame = window.requestAnimationFrame(look);
        return;
      }
      const shownSteps = availableSteps(all, (sel) => !!findTarget(sel));
      setRequest(null);
      if (request === 'auto') ended.current = true;
      if (!shownSteps.length) {
        returnRef.current = null;
        return;
      }
      const a = document.activeElement;
      if (a && a !== document.body && a.isConnected) returnRef.current = focusHomeOf(a);
      setRun({ ids: shownSteps.map((s) => s.id), index: 0, record: !!user?.mustSeeTour });
    };
    frame = window.requestAnimationFrame(look);
    return () => window.cancelAnimationFrame(frame);
  }, [request, run, pathname, noticesOpen, featuresLoaded, phone, canOpen, user]);

  const finish = useCallback(
    (result) => {
      const r = runRef.current;
      if (!r) return;
      setRun(null);
      setGeom(null);
      ended.current = true;
      if (user?.id) writeDismissed(user.id);
      window.requestAnimationFrame(() => {
        const back = [returnRef.current, originRef.current].find(
          (el) => el && el !== document.body && el.isConnected && typeof el.focus === 'function',
        );
        returnRef.current = null;
        originRef.current = null;
        back?.focus({ preventScroll: true });
        if (back && document.activeElement === back) return;
        const h = document.querySelector('#main h1');
        if (h) {
          if (!h.hasAttribute('tabindex')) h.setAttribute('tabindex', '-1');
          h.focus({ preventScroll: true });
        }
      });
      if (r.record)
        tourApi
          .finish(result)
          .then(() => refresh())
          .catch(() => undefined);
    },
    [user?.id, refresh],
  );

  const next = useCallback(() => {
    const r = runRef.current;
    if (!r) return;
    if (r.index >= countRef.current - 1) finish('done');
    else setRun({ ...r, index: r.index + 1 });
  }, [finish]);

  const back = useCallback(() => {
    const r = runRef.current;
    if (r && r.index > 0) setRun({ ...r, index: r.index - 1 });
  }, []);

  // Leaving Home (the browser's back button) ends the tour as skipped: its pointers are all on Home.
  useEffect(() => {
    if (runRef.current && pathname !== '/') finish('skipped');
  }, [pathname, finish]);

  // Focus stays in the card. A menu that just closed (the account menu's "Take the tour again") hands focus back to its
  // button a few milliseconds later, maybe as the tour opens: from the moment a run is asked for, wherever focus goes is
  // where it returns when the tour ends, and while the tour is open it is brought back to the card.
  const active = !!(request || run);
  useEffect(() => {
    if (!active) return undefined;
    const onFocus = (e) => {
      const card = cardRef.current;
      if (card?.contains(e.target) || e.target.closest?.('.mantine-Notifications-root')) return;
      returnRef.current = focusHomeOf(e.target);
      if (runRef.current && card) card.querySelector('[data-autofocus]')?.focus({ preventScroll: true });
    };
    document.addEventListener('focusin', onFocus);
    return () => document.removeEventListener('focusin', onFocus);
  }, [active]);

  // Keys, before anything else on the page sees them: the app's own shortcuts (search) wait until the tour ends.
  useEffect(() => {
    if (!run) return undefined;
    const onKey = (e) => {
      if (e.isComposing) return;
      const act = keyAction(e.key);
      if (!act || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) {
        if (e.ctrlKey || e.metaKey) e.stopPropagation();
        return;
      }
      // Enter on a button of the card presses that button (Back, Skip tour), as everywhere else.
      const a = document.activeElement;
      if (e.key === 'Enter' && a?.tagName === 'BUTTON' && cardRef.current?.contains(a)) return;
      e.preventDefault();
      e.stopPropagation();
      if (act === 'skip') finish('skipped');
      else if (act === 'next') next();
      else back();
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [run, finish, next, back]);

  // Bring the target into view, clear of the toolbar and the tab bar.
  const stepId = step?.id;
  useEffect(() => {
    if (!stepId) return;
    const el = findTarget(stepRef.current?.selector);
    if (!el) return;
    const r = el.getBoundingClientRect();
    const bottom = window.innerHeight - (phone ? CLEAR_BOTTOM_PHONE : 16);
    if (r.top < CLEAR_TOP || r.bottom > bottom)
      el.scrollIntoView({ block: 'center', inline: 'nearest', behavior: reducedMotion() ? 'auto' : 'smooth' });
  }, [stepId, phone]);

  // A step whose Back button had focus as it went away: focus goes to Next, so it stays in the card.
  useEffect(() => {
    const card = cardRef.current;
    if (!card || !stepId || card.contains(document.activeElement)) return;
    card.querySelector('[data-autofocus]')?.focus({ preventScroll: true });
  }, [stepId]);

  // Follow the target every frame while open: scrolling, resizing, turning the phone and content loading above it
  // all move it. The card is measured too, since its height depends on its width and the words.
  const open = !!run;
  useLayoutEffect(() => {
    if (!open) return undefined;
    let frame = 0;
    let lastKey = '';
    const tick = () => {
      const s = stepRef.current;
      const el = s ? findTarget(s.selector) : null;
      const view = { width: document.documentElement.clientWidth || window.innerWidth, height: window.innerHeight };
      const width = cardWidth({ phone, viewWidth: view.width });
      const card = { width, height: cardRef.current?.offsetHeight || 180 };
      let spot = null;
      let pos;
      if (el) {
        const rect = el.getBoundingClientRect();
        spot = spotlightBox(rect, { pad: PAD, radius: radiusOf(el, rect) });
        pos = placeCard({ spot, card, view, sides: s.sides });
      } else {
        pos = { side: 'none', top: Math.round((view.height - card.height) / 2), left: Math.round((view.width - width) / 2) };
      }
      const key = JSON.stringify([spot, pos, width]);
      if (key !== lastKey) {
        lastKey = key;
        setGeom({ spot, pos, width });
      }
      frame = window.requestAnimationFrame(tick);
    };
    tick();
    return () => window.cancelAnimationFrame(frame);
  }, [open, phone]);

  if (!run || !step) return null;
  const count = steps.length;
  const keepFocus = (e) => {
    if (!cardRef.current?.contains(e.target)) e.preventDefault();
  };
  const said = `${stepLabel(index, count)}. ${step.title}. ${step.body}`;
  const spot = geom?.spot;

  return (
    <Portal>
      <div
        className="hj-tour"
        data-phone={phone || undefined}
        // The page underneath does not respond while the tour is open, and a press beside the card keeps focus in it.
        onPointerDown={keepFocus}
        onMouseDown={keepFocus}
      >
        {spot ? (
          <div
            className="hj-tour-spot"
            aria-hidden
            style={{ top: spot.top, left: spot.left, width: spot.width, height: spot.height, borderRadius: spot.radius }}
          />
        ) : (
          <div className="hj-tour-scrim" aria-hidden />
        )}
        <FocusTrap active={!!geom}>
          <div
            ref={cardRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby={titleId}
            aria-describedby={bodyId}
            className="hj-tour-card"
            data-side={geom?.pos.side}
            data-placed={geom ? '' : undefined}
            style={{ top: geom?.pos.top ?? 0, left: geom?.pos.left ?? 0, width: geom?.width ?? 320 }}
          >
            <div className="hj-tour-count">{stepLabel(index, count)}</div>
            <h2 id={titleId} className="hj-tour-title">
              {step.title}
            </h2>
            <p id={bodyId} className="hj-tour-body">
              {step.body}
            </p>
            <div className="hj-tour-actions">
              <Button variant="subtle" color="gray" size="sm" px={10} onClick={() => finish('skipped')}>
                Skip tour
              </Button>
              <div className="hj-tour-nav">
                {index > 0 ? (
                  <Button variant="default" size="sm" onClick={back}>
                    Back
                  </Button>
                ) : null}
                <Button size="sm" data-autofocus onClick={next}>
                  {last ? 'Done' : 'Next'}
                </Button>
              </div>
            </div>
            <div className="hj-visually-hidden" aria-live="polite" aria-atomic="true">
              {said}
            </div>
          </div>
        </FocusTrap>
      </div>
    </Portal>
  );
}
