import { Text, Tooltip } from '@mantine/core';
import { IconArrowRight } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { toneVar } from './StatusBadge';

function show(value) {
  if (value === null || value === undefined || value === '') return '—';
  return typeof value === 'number' ? value.toLocaleString('en-US') : value;
}

/**
 * A row of headline numbers inside one panel (audit 03 KPI-1, KPI-2, KPI-4).
 *
 * Each stat: `{ key, label, value, hint?, tone?, help?, to?, onClick?, active?, ariaLabel? }`.
 * - Labels wrap and are never cut; the grid fits as many columns of at least `minWidth` px as there is room for, and
 *   the dividers stay even however the cells wrap.
 * - A stat with `to` (a path, with its filters in the query string) is a link to the records behind the number; one
 *   with `onClick` is a button (a filter, then pass `active`). Only those look and act clickable.
 * - `help` is the definition of the number: a tooltip on hover, and read out to screen readers.
 */
export function StatStrip({ stats, minWidth = 168, label }) {
  return (
    <div className="hj-stats" style={{ '--hj-stat-min': `${minWidth}px` }} role={label ? 'group' : undefined} aria-label={label}>
      <div className="hj-stats-grid">
        {stats.map((s) => (
          <StatCell key={s.key} stat={s} />
        ))}
      </div>
    </div>
  );
}

function StatCell({ stat: s }) {
  const interactive = !!(s.to || s.onClick);
  const body = (
    <>
      <span className="hj-stat-label">
        {s.tone ? <span className="hj-dot" style={{ background: toneVar(s.tone) }} aria-hidden /> : null}
        <span>{s.label}</span>
      </span>
      <span className="hj-stat-value">{show(s.value)}</span>
      {s.hint ? <span className="hj-stat-hint">{s.hint}</span> : null}
      {s.help ? <span className="hj-visually-hidden">{`. ${s.help}`}</span> : null}
      {interactive ? <IconArrowRight className="hj-stat-go" size={15} stroke={1.8} aria-hidden /> : null}
    </>
  );
  const common = {
    className: 'hj-stat',
    'data-interactive': interactive || undefined,
    'data-active': s.active || undefined,
    'aria-label': s.ariaLabel,
  };
  let cell;
  if (s.to)
    cell = (
      <Link {...common} to={s.to} aria-current={s.active ? 'true' : undefined}>
        {body}
      </Link>
    );
  else if (s.onClick)
    cell = (
      <button {...common} type="button" onClick={s.onClick} aria-pressed={s.active === undefined ? undefined : !!s.active}>
        {body}
      </button>
    );
  else cell = <div {...common}>{body}</div>;
  if (!s.help) return cell;
  return (
    <Tooltip label={s.help} maw={300} position="top-start" openDelay={400}>
      {cell}
    </Tooltip>
  );
}

/** Older call sites pass {key,label,value,hint}. */
export function KpiTiles({ tiles }) {
  return <StatStrip stats={tiles} />;
}

/**
 * Daily bars with a 0–100 scale. Days with no working data (weekends, holidays) render as a short grey tick,
 * so gaps read as "no work day" instead of "zero attendance". Drawn in CSS pixels at the card's real width, so the
 * axis text stays 11-12 px on any screen (audit 03 CHT-1).
 */

/** Small "label: value" pair used in detail panels. */
export function Field({ label, children, tip }) {
  const body = (
    <Text size="sm" fw={500} style={{ overflowWrap: 'anywhere' }}>
      {children}
    </Text>
  );
  return (
    <div>
      <Text size="xs" c="dimmed" mb={2}>
        {label}
      </Text>
      {tip ? <Tooltip label={tip}>{body}</Tooltip> : body}
    </div>
  );
}
