import { Group, Paper, Text, Tooltip } from '@mantine/core';
import { fmtDateLong, fmtTime } from '../lib/format';
import { statusLabel, toneColor } from './StatusBadge';

/**
 * A BS month of attendance, a cell a day: the Nepali day with the English date, the day's status as a dot and a word,
 * minutes late and the first check-in and last check-out. Shared by the employee's own month (My attendance) and the
 * Attendance tab of an employee's record. `grid` is lib/bs bsMonthGrid's cells; `byDate` the day records by AD date;
 * `holidays` lib/bs holidayMap's map; `offByDate` the weekly-off days by AD date; `highlighted(ad)` marks the days a
 * filter picks while `show` is set; `statusOf(day)` reads a record's status (today's open day as working).
 */
export function AttendanceCalendar({ grid, byDate, holidays, offByDate, selected, onSelect, show, highlighted, statusOf, todayIso }) {
  const isOff = (c) => offByDate.get(c.ad) ?? c.weeklyOff;
  return (
    <Paper withBorder p="sm" style={{ overflowX: 'auto' }}>
      {/* Seven columns fit a 320 px phone without scrolling sideways; a day stays a tall target (72 px). */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7, minmax(32px, 1fr))', gap: 'clamp(3px, 1vw, 4px)' }}>
        {['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map((d, i) => (
          <Text
            key={d}
            ta="center"
            className="mono"
            fz={10.5}
            c={i === 6 ? 'var(--hj-bad)' : 'dimmed'}
            py={4}
            style={{ letterSpacing: '0.08em', textTransform: 'uppercase' }}
          >
            {d}
          </Text>
        ))}
        {grid.map((c) => {
          const d = byDate.get(c.ad);
          const hol = holidays.get(c.ad);
          const st = d ? statusOf(d) : null;
          const isToday = c.ad === todayIso;
          const isSel = selected === c.ad;
          const adDay = Number(c.ad.slice(8, 10));
          return (
            <button
              key={c.ad}
              type="button"
              onClick={() => onSelect(c.ad)}
              disabled={!c.inMonth}
              className="hj-cal-cell"
              // Named by what it shows (WCAG 2.5.3, UX-013): the day, then hidden words that complete the date.
              style={{
                minHeight: 72,
                borderRadius: 8,
                textAlign: 'left',
                font: 'inherit',
                // Days of other months and, while a filter is on, the days it does not pick are drawn in the
                // secondary text colour instead of being faded (UX-017: never mute by opacity).
                color: !c.inMonth || (show && !highlighted(c.ad)) ? 'var(--mantine-color-dimmed)' : 'inherit',
                border: isSel || highlighted(c.ad) ? '1px solid var(--hj-hydro)' : '1px solid var(--hj-line-soft)',
                boxShadow: isSel || highlighted(c.ad) ? '0 0 0 1px var(--hj-hydro)' : undefined,
                background: isOff(c) || hol?.off ? 'var(--hj-canvas)' : 'var(--hj-surface)',
                cursor: c.inMonth ? 'pointer' : 'default',
                display: 'flex',
                flexDirection: 'column',
                gap: 2,
              }}
            >
              {/* Side by side where there is room; on a phone the English date wraps under the Nepali day. */}
              <Group justify="space-between" wrap="wrap" gap={0} rowGap={0}>
                <span
                  className="hj-day num"
                  data-size="sm"
                  data-today={isToday || undefined}
                  style={isToday ? undefined : { color: isOff(c) || hol?.off ? 'var(--hj-bad)' : undefined }}
                >
                  {c.bs.day}
                  <span className="hj-visually-hidden"> {fmtDateLong(c.ad).replace(/^\d+\s*/, '')}, AD</span>
                </span>
                <Text className="mono" fz={10} c="dimmed">
                  {adDay === 1 || c === grid[0]
                    ? `${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][Number(c.ad.slice(5, 7)) - 1]} ${adDay}`
                    : adDay}
                </Text>
              </Group>
              {d && d.late_min > 0 ? (
                <Tooltip label={`${d.late_min} min late`}>
                  <Text size="xs" c="var(--hj-warn)" className="num" visibleFrom="sm">
                    {d.late_min} min late
                  </Text>
                </Tooltip>
              ) : null}
              {st ? (
                <Group gap={5} wrap="nowrap" visibleFrom="md">
                  <span className="hj-dot" style={{ background: toneColor(st) }} aria-hidden />
                  <Text size="xs" truncate title={statusLabel(st)}>
                    {statusLabel(st)}
                  </Text>
                </Group>
              ) : hol ? (
                <Text size="xs" c="dimmed" truncate visibleFrom="md" title={hol.label}>
                  {hol.label}
                </Text>
              ) : null}
              {st || hol ? (
                <Group hiddenFrom="md">
                  {st ? <span className="hj-dot" style={{ background: toneColor(st) }} aria-hidden title={statusLabel(st)} /> : null}
                  <span className="hj-visually-hidden">{st ? statusLabel(st) : hol.label}</span>
                </Group>
              ) : null}
              {d?.first_in ? (
                <Text size="xs" c="dimmed" className="num" visibleFrom="sm">
                  {fmtTime(d.first_in)}
                  {d.last_out ? `–${fmtTime(d.last_out)}` : ''}
                </Text>
              ) : null}
            </button>
          );
        })}
      </div>
    </Paper>
  );
}
