import { Avatar, Paper, Skeleton, UnstyledButton } from '@mantine/core';
import { IconClockHour4 } from '@tabler/icons-react';
import { useId } from 'react';
import { punch as punchApi } from '../../api';
import { fmtTime } from '../../lib/format';
import { directionLabel, sourceLabel } from './home';
import './home.css';

/**
 * Today on the employee home: the day's clock-ins and clock-outs as a timeline (the time, a dot on a rail, what it was
 * and where it came from, the photo of a clock-in from home), and whatever `children` adds at the foot (the project
 * timer, when the company tracks time). `onViewPhoto({ id, at })` opens a photo; while `loading`, two quiet bars stand
 * in for the rows so "nothing yet" is said only when it is true.
 */
export function TodayCard({ punches, loading = false, onViewPhoto, children }) {
  const titleId = useId();
  return (
    <Paper withBorder component="section" aria-labelledby={titleId} aria-busy={loading || undefined} className="hj-home-card hj-home-today">
      <div className="hj-home-head">
        <h2 id={titleId} className="hj-home-title">
          Today
        </h2>
      </div>
      {loading ? (
        <div className="hj-home-today-wait" aria-hidden>
          <Skeleton height={12} width="70%" radius="xl" />
          <Skeleton height={12} width="45%" radius="xl" />
        </div>
      ) : punches.length === 0 ? (
        <p className="hj-home-empty">
          <IconClockHour4 size={20} stroke={1.5} aria-hidden />
          Nothing yet. Your clock-ins and clock-outs for today will show here.
        </p>
      ) : (
        <ol className="hj-home-timeline">
          {punches.map((p) => (
            <li key={p.id} className="hj-home-event" data-direction={p.direction}>
              <span className="hj-home-event-time">{fmtTime(p.punched_at)}</span>
              <span className="hj-home-event-mark" aria-hidden />
              <span className="hj-home-event-what">
                <span className="hj-home-event-title" data-superseded={p.superseded ? '' : undefined}>
                  {directionLabel(p.direction)}
                </span>
                <span className="hj-home-event-meta">{p.remote ? 'From home' : sourceLabel(p.source)}</span>
              </span>
              {p.photo_id ? (
                <UnstyledButton
                  className="hj-home-photo"
                  aria-label="View clock-in photo"
                  onClick={() => onViewPhoto({ id: p.photo_id, at: p.punched_at })}
                >
                  <Avatar src={punchApi.photoUrl(p.photo_id)} size={32} radius="xl" />
                </UnstyledButton>
              ) : (
                <span />
              )}
            </li>
          ))}
        </ol>
      )}
      {children}
    </Paper>
  );
}
