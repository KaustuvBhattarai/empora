import { Group, Stack, Text, Tooltip } from '@mantine/core';
import { fmtTime, NPT_OFFSET_MIN, plural } from '../lib/format';

const minuteOfDay = (iso) => {
  const d = new Date(Date.parse(iso) + NPT_OFFSET_MIN * 60_000);
  return d.getUTCHours() * 60 + d.getUTCMinutes();
};
const toMinutes = (hm) => {
  if (!hm) return null;
  const [h, m] = hm.split(':').map(Number);
  return (h ?? 0) * 60 + (m ?? 0);
};
const hhmm = (m) => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;

/** One lane: a shift's clock-ins on its own time axis, with its start and grace drawn as a band. */
function Ribbon({ marks, start, grace }) {
  const times = marks.map((a) => minuteOfDay(a.at));
  // Zoom to the arrivals that actually happened, always keeping the shift start (when there is one) in view.
  const anchor = start ?? (times.length ? Math.min(...times) + 60 : 600);
  const from = Math.floor((Math.min(anchor - 60, ...times) - 10) / 30) * 30;
  const to = Math.ceil((Math.max(anchor + 60, ...times) + 10) / 30) * 30;
  const span = to - from;
  const pos = (m) => `${((Math.min(Math.max(m, from), to) - from) / span) * 100}%`;
  const bucket = Math.max(2, Math.round(span / 60)); // minutes per column
  const stacks = new Map();
  const placed = marks.map((a, i) => {
    const m = times[i];
    const b = Math.floor(m / bucket);
    const level = stacks.get(b) ?? 0;
    stacks.set(b, level + 1);
    return { ...a, m, level };
  });
  const hours = [];
  // Hour labels only where they fit: every 30 minutes on a short axis, every hour or two on a long one.
  const step = span > 360 ? 120 : span > 180 ? 60 : 30;
  for (let t = Math.ceil(from / step) * step; t <= to; t += step) hours.push(t);
  const maxLevel = Math.max(3, ...placed.map((m) => m.level + 1));
  const rowH = 11;
  const height = maxLevel * rowH + 8;
  return (
    // Inset by half a time label, so the labels centred under the two ends of the axis stay inside the card.
    <div style={{ padding: '0 18px' }}>
      <div style={{ position: 'relative', height, borderBottom: '1px solid var(--hj-line)' }}>
        {start !== null ? (
          <div
            style={{
              position: 'absolute',
              left: pos(start),
              width: `${((grace ?? 0) / span) * 100}%`,
              top: 0,
              bottom: 0,
              background: 'var(--mantine-color-green-light)',
              borderLeft: '1.5px solid var(--hj-success)',
            }}
          />
        ) : null}
        {placed.map((m) => (
          <Tooltip key={m.employeeId} label={`${m.name}, ${fmtTime(m.at)}${m.lateMin > 0 ? ` (${m.lateMin} min late)` : ''}`}>
            <div
              style={{
                position: 'absolute',
                left: `calc(${pos(Math.floor(m.m / bucket) * bucket)} + 1px)`,
                bottom: 4 + m.level * rowH,
                width: 9,
                height: 9,
                borderRadius: 2,
                background: m.lateMin > 0 ? 'var(--hj-warning)' : 'var(--hj-success)',
              }}
            />
          </Tooltip>
        ))}
      </div>
      <div style={{ position: 'relative', height: 20 }}>
        {hours.map((h) => (
          <Text
            key={h}
            size="xs"
            c="dimmed"
            className="num"
            style={{ position: 'absolute', left: pos(h), transform: 'translateX(-50%)', top: 4 }}
          >
            {hhmm(h)}
          </Text>
        ))}
      </div>
    </div>
  );
}

function laneTitle(s) {
  if (!s.id) return 'No shift assigned';
  return `${s.name ?? s.code} (${s.start}–${s.end})`;
}

/**
 * The day's arrivals as one ribbon per shift (05 §6.2 #25): every first clock-in is a mark on the time axis of the
 * shift that person works today, next to that shift's start and grace, so a morning, a day and a night shift are each
 * measured against their own start. Marks stack upward when people arrive within the same few minutes.
 *
 * shifts: [{id, code, name, start, end, graceMin, expected, arrived, late}] (the dashboard's `arrivals.shifts`);
 * marks: [{employeeId, name, at, lateMin, shiftId}].
 */
export function ArrivalsRibbon({ shifts, marks }) {
  const lanes = shifts.filter((s) => s.expected > 0 || s.arrived > 0);
  if (!lanes.length)
    return (
      <Text size="sm" c="dimmed">
        No one is expected at work today.
      </Text>
    );
  return (
    <Stack gap="lg">
      {lanes.map((s) => (
        <div key={s.id ?? 'none'}>
          {lanes.length > 1 || !s.id ? (
            <Group justify="space-between" gap="xs" mb={6} wrap="wrap">
              <Text size="sm" fw={500}>
                {laneTitle(s)}
              </Text>
              <Text size="xs" c="dimmed" className="num">
                {s.arrived} of {s.expected} in{s.late ? `, ${s.late} late` : ''}
              </Text>
            </Group>
          ) : null}
          <Ribbon marks={marks.filter((m) => (m.shiftId ?? null) === (s.id ?? null))} start={toMinutes(s.start)} grace={s.graceMin} />
        </div>
      ))}
      <Group gap="lg">
        <Group gap={6}>
          <span style={{ width: 9, height: 9, borderRadius: 2, background: 'var(--hj-success)' }} />
          <Text size="xs" c="dimmed">
            On time
          </Text>
        </Group>
        <Group gap={6}>
          <span style={{ width: 9, height: 9, borderRadius: 2, background: 'var(--hj-warning)' }} />
          <Text size="xs" c="dimmed">
            Late
          </Text>
        </Group>
        <Group gap={6}>
          <span
            style={{ width: 10, height: 10, background: 'var(--mantine-color-green-light)', borderLeft: '1.5px solid var(--hj-success)' }}
          />
          <Text size="xs" c="dimmed">
            {lanes.length === 1 && lanes[0].id
              ? `Shift start ${lanes[0].start} and ${plural(lanes[0].graceMin ?? 0, 'minute')} grace`
              : 'Shift start and grace'}
          </Text>
        </Group>
      </Group>
    </Stack>
  );
}
