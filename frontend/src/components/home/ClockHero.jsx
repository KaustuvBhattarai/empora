import { Loader, Paper, Skeleton } from '@mantine/core';
import { IconAlertTriangle } from '@tabler/icons-react';
import { useId } from 'react';
import { minutesToHm } from '../../lib/format';
import { CountUp } from '../visual/CountUp';
import { Ring } from '../visual/Ring';
import { directionLabel } from './home';
import './home.css';

const RING = 232;
const STROKE = 16;
// The worked time counts in whole minutes: the in-between values of the count-up are rounded too.
const hm = (n) => minutesToHm(Math.max(0, Math.round(n)));

/**
 * The hero of the employee home: today's work as a ring against the shift, with the clock-in or clock-out button in
 * its middle and the worked time beside it, the one large figure of the page. After a punch is saved, a check draws
 * itself in the button for a moment before it offers the next action.
 *
 * - `ready`: today's punches have loaded (or failed to), so the next direction is known; until then the ring waits.
 * - `state`: `{ line, tone }`, what the person last did, with a dot in a status colour; `badge`: the day's status.
 * - `worked`, `goal` (`{ minutes, fromShift }`, lib dayGoal), `clockedIn`, `shiftLine`, `flags` (sentences).
 * - `action`: `{ label, icon, onClick }`, the button; `secondary`: an element under the figures (the office clock-in
 *   when the person works from home).
 * - `busy`: a punch is being sent; `done`: the direction just saved, for the check.
 */
export function ClockHero({ ready, state, badge, worked, goal, clockedIn, shiftLine, flags, action, secondary, busy, done }) {
  const titleId = useId();
  const full = worked >= goal.minutes;
  const length = minutesToHm(goal.minutes);
  const goalLine = full
    ? goal.fromShift
      ? `Your ${length} shift is done`
      : 'A full 8-hour day is done'
    : goal.fromShift
      ? `of your ${length} shift`
      : 'of an 8-hour day';
  const Icon = action.icon;
  const blocked = busy || !!done;

  return (
    <Paper withBorder component="section" aria-labelledby={titleId} aria-busy={!ready || undefined} className="hj-home-card hj-home-clock">
      <h2 id={titleId} className="hj-visually-hidden">
        Clock in and out
      </h2>
      <div className="hj-home-clock-state">
        {ready ? (
          <span className="hj-home-clock-line">
            <span className="hj-dot" style={{ background: state.tone }} aria-hidden />
            {state.line}
          </span>
        ) : (
          <Skeleton height={14} width={160} radius="xl" />
        )}
        {badge}
      </div>

      <div className="hj-home-clock-main">
        <Ring
          size={RING}
          thickness={STROKE}
          total={goal.minutes}
          segments={[{ key: 'worked', value: Math.min(worked, goal.minutes), color: 'var(--hj-accent)' }]}
        >
          {ready ? (
            <button
              type="button"
              className="hj-home-punch"
              data-tour="clock"
              data-done={done ? '' : undefined}
              aria-disabled={blocked || undefined}
              aria-busy={busy || undefined}
              onClick={() => {
                if (!blocked) action.onClick();
              }}
            >
              {done ? (
                <svg className="hj-home-check" viewBox="0 0 48 48" aria-hidden="true" focusable="false">
                  <path className="hj-draw" pathLength="1" d="M13 25.5l7.5 7.5L35.5 16" />
                </svg>
              ) : busy ? (
                <Loader size={28} color="var(--hj-on-filled)" aria-hidden />
              ) : (
                <Icon size={30} stroke={1.7} aria-hidden />
              )}
              <span>{done ? directionLabel(done) : action.label}</span>
            </button>
          ) : (
            <Skeleton circle height={156} />
          )}
        </Ring>

        {ready ? (
          <div className="hj-home-clock-figures">
            <div className="hj-home-eyebrow">{clockedIn ? 'Worked so far' : 'Worked today'}</div>
            <div className="hj-figure hj-home-worked">
              <CountUp value={worked} format={hm} />
            </div>
            <div className="hj-home-goal">{goalLine}</div>
            <div className="hj-home-shift">{shiftLine}</div>
            {secondary ? <div className="hj-home-secondary">{secondary}</div> : null}
          </div>
        ) : (
          // Nothing is said about the day (not even "no shift") until it has loaded.
          <div className="hj-home-clock-figures hj-home-clock-wait" aria-hidden>
            <Skeleton height={12} width={96} radius="xl" />
            <Skeleton height={44} width={176} radius="md" />
            <Skeleton height={12} width={148} radius="xl" />
          </div>
        )}
      </div>

      {flags.length ? (
        <ul className="hj-home-flags">
          {flags.map((f, i) => (
            <li key={i}>
              <IconAlertTriangle size={16} stroke={1.6} aria-hidden />
              {f}
            </li>
          ))}
        </ul>
      ) : null}
    </Paper>
  );
}
