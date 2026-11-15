import { Group, Paper, Text, Tooltip } from '@mantine/core';
import { IconArrowRight } from '@tabler/icons-react';
import { Link, useNavigate } from 'react-router-dom';
import { fmtAd } from '../lib/format';
import { useElementWidth } from './charts/useElementWidth';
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
/**
 * A bar per day. `hrefFor(point)` makes each bar with a value a link (keyboard focusable, opens in a new tab with a
 * modifier key) to the records behind it, for example that day's attendance; `linkHint` names where it goes.
 */
export function TrendBars({ points, label, max = 100, suffix = '%', height = 160, action, hrefFor, linkHint }) {
  const navigate = useNavigate();
  const [ref, measured] = useElementWidth();
  const w = Math.max(240, measured || 720);
  const h = height;
  const top = 8;
  const bottom = 24;
  const left = 38;
  const plotH = h - top - bottom;
  const n = Math.max(points.length, 1);
  const bw = (w - left) / n;
  const values = points.map((p) => p.value).filter((v) => v !== null);
  const avg = values.length ? values.reduce((a, b) => a + b, 0) / values.length : null;
  const ticks = [0, 50, 100].map((t) => (t * max) / 100);
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor((w - left) / 64))));
  return (
    <Paper withBorder p="lg">
      <Group justify="space-between" mb="sm" align="flex-start">
        <div>
          <Text fw={600} size="sm">
            {label}
          </Text>
          <Text size="xs" c="dimmed">
            {points.length ? `${fmtAd(points[0].date)} to ${fmtAd(points[points.length - 1].date)}` : 'No data yet'}
          </Text>
        </div>
        <Group gap="lg">
          {avg !== null ? (
            <div style={{ textAlign: 'right' }}>
              <Text size="xs" c="dimmed">
                Average
              </Text>
              <Text fw={600} className="num">
                {Math.round(avg)}
                {suffix}
              </Text>
            </div>
          ) : null}
          {action}
        </Group>
      </Group>
      <div ref={ref}>
        <svg
          viewBox={`0 0 ${w} ${h}`}
          width="100%"
          height={h}
          role="img"
          aria-label={label}
          style={{ display: 'block', overflow: 'visible' }}
        >
          {ticks.map((t) => {
            const y = top + plotH - (plotH * t) / max;
            return (
              <g key={t}>
                <line x1={left} x2={w} y1={y} y2={y} stroke="var(--hj-line-soft)" />
                <text x={left - 8} y={y + 4} textAnchor="end" fontSize="11" fill="var(--hj-muted)">
                  {t}
                  {suffix}
                </text>
              </g>
            );
          })}
          {points.map((p, i) => {
            const x = left + i * bw + bw * 0.18;
            const bwInner = Math.max(2, bw * 0.64);
            if (p.value === null)
              return (
                <rect key={p.date} x={x} y={top + plotH - 2} width={bwInner} height={2} rx={1} fill="var(--hj-line)">
                  <title>{`${fmtAd(p.date)}: no working day`}</title>
                </rect>
              );
            const bh = Math.max(2, (plotH * p.value) / max);
            const text = `${fmtAd(p.date)}: ${p.value}${suffix}`;
            const href = hrefFor ? hrefFor(p) : null;
            const bar = (
              <rect
                key={p.date}
                x={x}
                y={top + plotH - bh}
                width={bwInner}
                height={bh}
                rx={Math.min(3, bwInner / 2)}
                fill="var(--hj-accent)"
                opacity={i === points.length - 1 ? 1 : 0.78}
              >
                <title>{href && linkHint ? `${text}. ${linkHint}` : text}</title>
              </rect>
            );
            if (!href) return bar;
            return (
              <a
                key={p.date}
                href={href}
                className="hj-bar-link"
                aria-label={linkHint ? `${text}. ${linkHint}` : text}
                onClick={(e) => {
                  if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
                  e.preventDefault();
                  navigate(href);
                }}
              >
                {/* A full-height hit area, so short bars are as easy to click as tall ones. */}
                <rect x={left + i * bw} y={top} width={bw} height={plotH} fill="transparent" />
                {bar}
              </a>
            );
          })}
          {points.map((p, i) =>
            i % every === 0 || i === n - 1 ? (
              <text key={`l${p.date}`} x={left + i * bw + bw / 2} y={h - 6} textAnchor="middle" fontSize="11" fill="var(--hj-muted)">
                {fmtAd(p.date).replace(/ \d{4}$/, '')}
              </text>
            ) : null,
          )}
        </svg>
      </div>
    </Paper>
  );
}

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
