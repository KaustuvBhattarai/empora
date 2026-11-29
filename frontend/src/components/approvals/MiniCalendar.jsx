import { listOf, todayNpt } from '../../lib/format';
import { calendarWeeks, dayLabel, offDay, spanLabel } from './days';

const WEEKDAYS = ['S', 'M', 'T', 'W', 'T', 'F', 'S'];

/** In words, for the picture's label: the requested days, the days off among them, and the days others are off. */
function describeDays(from, to, cells, clashDates, offMap) {
  const asked = cells.filter((c) => c.inRange).map((c) => c.ad);
  const off = asked.filter((ad) => offDay(ad, offMap).off);
  const holidays = [...new Set(asked.map((ad) => offDay(ad, offMap).holiday).filter(Boolean))];
  const days = (xs) => listOf(xs.map((ad) => dayLabel(ad)));
  const parts = [`requested ${spanLabel(from, to)}`];
  if (off.length)
    parts.push(`${days(off)} ${off.length === 1 ? 'is a day' : 'are days'} off${holidays.length ? ` (${holidays.join(', ')})` : ''}`);
  if (clashDates.length) parts.push(`others in the team are off on ${days(clashDates)}`);
  return `${parts.join('; ')}.`;
}

/**
 * The weeks around a request, its days drawn as a band with filled ends, days off quiet (weekly offs and holidays,
 * from the company calendar when it is known), today in the accent, and a small dot under each day someone else in
 * the team is off. One picture with its meaning in words for screen readers; the card says the same in text.
 */
export function MiniCalendar({ from, to, offMap, clashDates = [] }) {
  const { rows, label } = calendarWeeks(from, to);
  if (!rows.length) return null;
  const today = todayNpt();
  const clash = new Set(clashDates);
  const cells = rows.flatMap((r) => r.cells ?? []);
  return (
    <div className="hj-ap-cal" role="img" aria-label={`Calendar, ${label}: ${describeDays(from, to, cells, clashDates, offMap)}`}>
      <div className="hj-ap-cal-label">{label}</div>
      <div className="hj-ap-cal-grid">
        {WEEKDAYS.map((w, i) => (
          <span key={`w${i}`} className="hj-ap-cal-wd">
            {w}
          </span>
        ))}
        {rows.map((r, ri) =>
          r.gap ? (
            <span key={`g${ri}`} className="hj-ap-cal-gap">
              {r.gap} more {r.gap === 1 ? 'week' : 'weeks'}
            </span>
          ) : (
            r.cells.map((c, i) => {
              const { off, holiday } = offDay(c.ad, offMap);
              // The band is drawn per row: it starts at the first requested day of the row and ends at its last.
              const prevIn = i > 0 && r.cells[i - 1].inRange;
              const nextIn = i < 6 && r.cells[i + 1].inRange;
              return (
                <span
                  key={c.ad}
                  className="hj-ap-cal-day"
                  title={holiday ?? undefined}
                  data-in={c.inRange || undefined}
                  data-edge={c.first || c.last || undefined}
                  data-band-start={(c.inRange && !prevIn) || undefined}
                  data-band-end={(c.inRange && !nextIn) || undefined}
                  data-off={off || undefined}
                  data-today={c.ad === today || undefined}
                  data-clash={clash.has(c.ad) || undefined}
                >
                  <span>{c.day ?? ''}</span>
                </span>
              );
            })
          ),
        )}
      </div>
    </div>
  );
}
