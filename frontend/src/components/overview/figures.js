import { addDays } from '../../lib/format';

/*
 * The Overview's arithmetic, kept apart from its drawing so it can be tested: today's parts of the headcount, the
 * week behind each trend line, the spans that keep a row of tiles full, and who is off when.
 */

const num = (v) => {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
};

// A count up to 9,999 written out in full; a larger one shortened to three figures (12.9K, 128K, 1.28M), so a big
// company's numbers still fit their tiles. The exact figure is a tap away on the page each tile opens.
const COMPACT = new Intl.NumberFormat('en-US', { notation: 'compact', maximumSignificantDigits: 3 });
export function compactCount(n) {
  const v = Math.round(Number(n) || 0);
  return Math.abs(v) < 10000 ? v.toLocaleString('en-US') : COMPACT.format(v);
}

/**
 * Today's attendance as parts of the active headcount, for the ring of the day. The four drawn parts never overlap:
 * in on time, late (people who clocked in after their shift start and grace, so a part of those in), absent, and on
 * leave for the whole day (a half-day leave counts as in, as the "In today" tile counts it). `notIn` is the
 * dashboard's count of people expected today who have not clocked in; it includes anyone already marked absent, as
 * the "not clocked in yet" list does.
 *
 * tiles: the dashboard's [{key, value}]; daily: its two weeks of figures (missing on an older server: no leave).
 */
export function dayParts({ tiles, daily, today, notIn }) {
  const tile = (key) => num(tiles?.find((t) => t.key === key)?.value);
  const headcount = tile('headcount');
  const present = tile('present');
  const late = Math.min(tile('late'), present);
  const absent = tile('absent');
  const onLeave = num((daily ?? []).find((d) => d.date === today)?.onLeave);
  return { headcount, present, onTime: present - late, late, absent, onLeave, notIn: num(notIn) };
}

/**
 * The last `n` working days of one daily figure, up to and including today, oldest first: [{date, value}]. A day
 * nobody was scheduled (a weekly off, a holiday) is left out rather than drawn as a day of zeros.
 */
export function workingWeek(daily, today, key, n = 7) {
  return (daily ?? [])
    .filter((d) => d.date <= today && num(d.scheduled) > 0)
    .slice(-n)
    .map((d) => ({ date: d.date, value: num(d[key]) }));
}

/**
 * The attendance rate of the last `n` working days before today ([{date, value}], oldest first) and their average.
 * Today is left out: until the day is over its rate only counts the people already worked out.
 */
export function rateWeek(trend, today, n = 7) {
  const points = (trend ?? [])
    .filter((p) => p.date < today && p.presentPct !== null && p.presentPct !== undefined)
    .slice(-n)
    .map((p) => ({ date: p.date, value: num(p.presentPct) }));
  const average = points.length ? points.reduce((s, p) => s + p.value, 0) / points.length : null;
  return { points, average };
}

/**
 * A sparkline's geometry in a `width` × `height` box: the path through the values and where the first and last sit. The
 * scale starts at zero for counts (`zero`), so three late arrivals never look like thirty; a rate uses its own range.
 * Null for fewer than two values: one point is not a line.
 */
export function sparkGeometry(values, { width, height, pad = 3, zero = true } = {}) {
  const v = (values ?? []).map(num);
  if (v.length < 2 || !(width > 0) || !(height > 0)) return null;
  const lo = zero ? Math.min(0, ...v) : Math.min(...v);
  let hi = Math.max(...v);
  if (hi === lo) hi = lo + 1;
  const x = (i) => pad + (i * (width - 2 * pad)) / (v.length - 1);
  const y = (n) => height - pad - ((n - lo) / (hi - lo)) * (height - 2 * pad);
  const round = (n) => Math.round(n * 100) / 100;
  const pts = v.map((n, i) => [round(x(i)), round(y(n))]);
  return {
    d: pts.map(([px, py], i) => `${i ? 'L' : 'M'}${px},${py}`).join(' '),
    first: { x: pts[0][0], y: pts[0][1] },
    last: { x: pts[pts.length - 1][0], y: pts[pts.length - 1][1] },
  };
}

/**
 * Spans on a 12-column grid that keep every row of `n` tiles full: at most `max` to a row, the rows as even as they
 * can be and the fuller ones first (5 tiles: three of 4, then two of 6). One tile spans the whole row.
 */
export function rowSpans(n, max = 4) {
  if (!(n > 0)) return [];
  const rows = Math.ceil(n / max);
  const base = Math.floor(n / rows);
  const extra = n % rows;
  const spans = [];
  for (let r = 0; r < rows; r += 1) {
    const count = base + (r < extra ? 1 : 0);
    for (let i = 0; i < count; i += 1) spans.push(12 / count);
  }
  return spans;
}

/** On two columns (a tablet): every tile takes one, and an odd last tile, or a lone one, the whole row. */
export function pairSpans(n) {
  return Array.from({ length: Math.max(0, n) }, (_, i) => (n % 2 && i === n - 1 ? 2 : 1));
}

/**
 * Who is off over `n` days from `from` (the team calendar's [{date, off: [...]}]), one lane per person, earliest
 * first: [{employeeId, name, bars: [{start, end, from, to, type, status, halfDay}]}], where start and end are day
 * indexes. Consecutive days of the same kind of leave join into one bar; a half day stays a bar of its own.
 */
export function leaveLanes(days, from, n = 14) {
  const index = new Map(Array.from({ length: n }, (_, i) => [addDays(from, i), i]));
  const people = new Map();
  for (const day of days ?? []) {
    const i = index.get(day.date);
    if (i === undefined) continue;
    for (const o of day.off ?? []) {
      if (!people.has(o.employeeId)) people.set(o.employeeId, { employeeId: o.employeeId, name: o.nameEn ?? '', cells: [] });
      people.get(o.employeeId).cells.push({ i, date: day.date, type: o.type, status: o.status, halfDay: Boolean(o.halfDay) });
    }
  }
  const lanes = [...people.values()].map((p) => {
    const bars = [];
    for (const c of p.cells.sort((a, b) => a.i - b.i)) {
      const last = bars[bars.length - 1];
      if (last && last.end >= c.i) continue; // a second request on a day already drawn
      if (last && last.end === c.i - 1 && last.type === c.type && last.status === c.status && !last.halfDay && !c.halfDay) {
        last.end = c.i;
        last.to = c.date;
      } else {
        bars.push({ start: c.i, end: c.i, from: c.date, to: c.date, type: c.type, status: c.status, halfDay: c.halfDay });
      }
    }
    return { employeeId: p.employeeId, name: p.name, bars };
  });
  return lanes.sort((a, b) => a.bars[0].start - b.bars[0].start || a.name.localeCompare(b.name));
}

/**
 * The parts of a ring with every part above zero at least `min` of the whole (a share of the circle), so a single
 * person late or absent still shows as a dot where the gaps between arcs would otherwise swallow them. The legend
 * beside the ring writes the exact numbers.
 */
export function ringParts(segments, total, min) {
  const whole =
    Math.max(
      Number(total) || 0,
      segments.reduce((n, s) => n + (Number(s.value) || 0), 0),
    ) || 1;
  return segments.map((s) => (Number(s.value) > 0 ? { ...s, value: Math.max(Number(s.value), min * whole) } : s));
}
