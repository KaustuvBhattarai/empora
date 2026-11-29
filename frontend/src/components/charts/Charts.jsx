import { Anchor, Group, Stack, Text } from '@mantine/core';
import { useElementSize, useReducedMotion } from '@mantine/hooks';
import { useId, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { compact, niceScale, useVizColors } from './palette';

/*
 * Charts (docs/design-system.md, "Charts"), drawn with Recharts. The plot is quiet so the data is the only loud thing:
 * hairline horizontal grid, no axis lines, 11 px axis text, bars at most 24 px wide with a rounded data-end, 2 px
 * lines, and a readout on hover and on keyboard focus. Every chart sits in a ChartCard, which holds the same numbers
 * as a table.
 */

/** The plot frame, the same for every chart, so the readouts and hit areas of a column chart can be laid over it. */
const AXIS_W = 44;
const AXIS_H = 26;
const MARGIN = { top: 10, right: 8, bottom: 0, left: 0 };
const TICK = { fontSize: 11, fill: 'var(--hj-muted)' };

/**
 * The readout of a hovered or focused mark: the value leads, the series name follows, and a short stroke of the
 * series colour keys each row. Text stays in ink colours.
 */
export function ChartTip({ title, rows, format }) {
  return (
    <div className="hj-chart-tip">
      <div className="hj-chart-tip-title">{title}</div>
      {rows.map((r) => (
        <div key={r.label} className="hj-chart-tip-row">
          <i style={{ background: r.color }} aria-hidden />
          <span>{r.label}</span>
          <b className="num">{r.value === null || r.value === undefined ? '—' : format(r.value)}</b>
        </div>
      ))}
    </div>
  );
}

/**
 * The one value a chart writes on its data (labels are selective, never a number on every point): the latest column's
 * on its cap, or a line's at its end. In ink, with a halo of the card's colour so a gridline never runs through it.
 */
function DataLabel({ x, y, text, surface, below = false }) {
  return (
    <text
      x={x}
      y={below ? y + 19 : y - 9}
      textAnchor="middle"
      className="hj-chart-datalabel"
      stroke={surface}
      strokeWidth={4}
      strokeLinejoin="round"
      paintOrder="stroke"
    >
      {text}
    </text>
  );
}

/** Where a readout sits over column `i` of `n`: above the plot, kept inside the card at both edges. */
function tipStyle(i, n) {
  const at = (i + 0.5) / n;
  return {
    left: `calc(${AXIS_W}px + (100% - ${AXIS_W + MARGIN.right}px) * ${at})`,
    transform: `translate(${at > 0.7 ? '-100%' : at < 0.3 ? '0' : '-50%'}, 0)`,
  };
}

/** A touch target is at least this wide (WCAG 2.5.8). */
const MIN_TARGET = 24;

/**
 * The hit areas of a column chart: one cell per category over the whole height of the plot, so a short bar is as easy
 * to point at as a tall one. A cell shows the readout on hover and on keyboard focus. With `onPick` it is a button;
 * with `hrefOf` a link; otherwise it only answers the pointer.
 *
 * When the columns are narrower than a touch target (30 days on a phone: 16.5 px each, UX-013), the plot becomes one
 * target instead: a finger or the pointer picks the column under it, and the keyboard moves with the arrow keys and
 * opens a column with Enter. It is a slider to assistive technology, its value the column's label. One tab stop
 * instead of thirty, too.
 */
function ColumnHits({ n, active, setActive, selected, onPick, hrefOf, labelOf, label }) {
  const { ref, width } = useElementSize();
  const navigate = useNavigate();
  const hintId = useId();
  const box = {
    left: AXIS_W,
    right: MARGIN.right,
    top: MARGIN.top,
    bottom: AXIS_H,
    gridTemplateColumns: `repeat(${Math.max(n, 1)}, 1fr)`,
  };
  const interactive = Boolean(onPick || hrefOf);
  if (interactive && n > 0 && width > 0 && width / n < MIN_TARGET) {
    const current = Math.min(n - 1, active ?? selected ?? 0);
    const at = (e) => {
      const r = e.currentTarget.getBoundingClientRect();
      return Math.min(n - 1, Math.max(0, Math.floor(((e.clientX - r.left) / r.width) * n)));
    };
    const open = (i) => (hrefOf ? navigate(hrefOf(i)) : onPick(i));
    const move = (i) => setActive(Math.min(n - 1, Math.max(0, i)));
    const keys = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 };
    return (
      <div
        ref={ref}
        className="hj-chart-hits"
        data-single
        style={box}
        role="slider"
        tabIndex={0}
        aria-label={label || 'Chart columns'}
        aria-valuemin={1}
        aria-valuemax={n}
        aria-valuenow={current + 1}
        aria-valuetext={labelOf(current)}
        aria-describedby={hintId}
        onPointerDown={(e) => move(at(e))}
        onPointerMove={(e) => move(at(e))}
        onPointerLeave={(e) => e.pointerType === 'mouse' && setActive(null)}
        onClick={(e) => open(at(e))}
        onFocus={() => move(current)}
        onBlur={() => setActive(null)}
        onKeyDown={(e) => {
          if (e.key in keys) move(current + keys[e.key]);
          else if (e.key === 'Home') move(0);
          else if (e.key === 'End') move(n - 1);
          else if (e.key === 'Enter' || e.key === ' ') open(current);
          else return;
          e.preventDefault();
        }}
      >
        <span id={hintId} className="hj-visually-hidden">
          Use the arrow keys to move between columns, and Enter to open one.
        </span>
        {Array.from({ length: n }, (_, i) => (
          <span
            key={i}
            className="hj-chart-hit"
            data-active={active === i || undefined}
            data-selected={selected === i || undefined}
            aria-hidden
          />
        ))}
      </div>
    );
  }
  return (
    <div ref={ref} className="hj-chart-hits" style={box} onPointerLeave={() => setActive(null)}>
      {Array.from({ length: n }, (_, i) => {
        const common = {
          className: 'hj-chart-hit',
          'data-active': active === i || undefined,
          'data-selected': selected === i || undefined,
          onPointerEnter: () => setActive(i),
          onFocus: () => setActive(i),
          onBlur: () => setActive(null),
        };
        const href = hrefOf ? hrefOf(i) : null;
        if (href)
          return (
            <Link key={i} {...common} to={href} aria-label={labelOf(i)}>
              {null}
            </Link>
          );
        if (onPick)
          return (
            <button key={i} {...common} type="button" aria-label={labelOf(i)} aria-pressed={selected === i} onClick={() => onPick(i)} />
          );
        return <span key={i} {...common} aria-hidden />;
      })}
    </div>
  );
}

/**
 * One bar of a column chart: a rounded data-end and a square foot on the baseline. In a stack, only the top segment
 * is rounded, and a 2 px gap in the surface colour separates each segment from the one under it.
 */
function ColumnShape({ x, y, width, height, fill, opacity, payload, keys, k, stacked }) {
  if (!(height > 0) || !(width > 0)) return null;
  const top = !stacked || keys.slice(k + 1).every((key) => !(payload[key] > 0));
  const bottom = !stacked || keys.slice(0, k).every((key) => !(payload[key] > 0));
  const h = Math.max(1, height - (bottom ? 0 : 2));
  const r = top ? Math.min(4, width / 2, h) : 0;
  return (
    <path
      d={`M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + width - r} Q${x + width},${y} ${x + width},${y + r} V${y + h} Z`}
      fill={fill}
      opacity={opacity}
    />
  );
}

/**
 * Columns per category (a month, a day). Several series stand side by side, or are stacked with `stacked`. `money`
 * writes rupee amounts (lakh and crore on the axis).
 *
 * Drill-down (audit 03 §4): with `onColumnClick(index)` every column is a button (pointer, Enter or Space) announced
 * as `columnLabel(index)`; `selected` keeps one column marked (the month whose records are shown under the chart).
 * `hrefFor(index)` makes a column a link instead.
 */
export function ColumnChart({
  labels,
  series,
  height = 220,
  stacked = false,
  money = false,
  format,
  ariaLabel,
  onColumnClick,
  columnLabel,
  hrefFor,
  selected = null,
  max,
  suffix = '',
}) {
  const c = useVizColors();
  const still = useReducedMotion();
  const [active, setActive] = useState(null);
  const n = labels.length;
  const fmt = format ?? ((v) => (money ? `Rs ${Math.round(v).toLocaleString('en-IN')}` : `${v.toLocaleString('en-US')}${suffix}`));
  const keys = series.map((s) => s.key);
  const colors = series.map((s, k) => s.color ?? c.series[k % c.series.length]);
  const data = labels.map((label, i) => {
    const row = { label };
    for (const s of series) row[s.key] = Math.max(0, s.values[i] ?? 0);
    return row;
  });
  const sums = labels.map((_, i) =>
    stacked ? series.reduce((sum, s) => sum + Math.max(0, s.values[i] ?? 0), 0) : Math.max(0, ...series.map((s) => s.values[i] ?? 0)),
  );
  const scale = max
    ? { top: max, ticks: [0, max / 2, max] }
    : niceScale(Math.max(0, ...sums), { integer: series.every((s) => s.values.every((v) => Number.isInteger(v ?? 0))) });
  const interactive = Boolean(onColumnClick || hrefFor);
  // The latest column's value (a stack's total) rides on its cap; columns side by side keep the readout and legend.
  const capLabel = n > 1 && (stacked || series.length === 1) && sums[n - 1] > 0;
  const capText = money ? `Rs ${compact(sums[n - 1], true)}` : fmt(sums[n - 1]);
  const labelOf = (i) =>
    columnLabel ? columnLabel(i) : `${labels[i]}: ${series.map((s) => `${s.label} ${fmt(s.values[i] ?? 0)}`).join(', ')}`;
  return (
    <div className="hj-chart" style={{ height }} role={interactive ? 'group' : 'img'} aria-label={ariaLabel}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={MARGIN} barGap={2} barCategoryGap="24%" accessibilityLayer={false}>
          <CartesianGrid vertical={false} stroke={c.grid} />
          <XAxis
            dataKey="label"
            height={AXIS_H}
            tickLine={false}
            axisLine={false}
            tick={TICK}
            interval="preserveStartEnd"
            minTickGap={10}
          />
          <YAxis
            width={AXIS_W}
            domain={[0, scale.top]}
            ticks={scale.ticks}
            tickLine={false}
            axisLine={false}
            tick={TICK}
            tickFormatter={(t) => `${compact(t, money)}${suffix && t !== 0 ? suffix : ''}`}
          />
          {series.map((s, k) => (
            <Bar
              key={s.key}
              dataKey={s.key}
              stackId={stacked ? 'stack' : undefined}
              fill={colors[k]}
              maxBarSize={24}
              isAnimationActive={!still}
              animationDuration={520}
              shape={(p) => <ColumnShape {...p} keys={keys} k={k} stacked={stacked} opacity={s.fade ? s.fade(p.index) : undefined} />}
            >
              {capLabel && k === series.length - 1 ? (
                <LabelList
                  dataKey={s.key}
                  content={(p) =>
                    p.index === n - 1 && Number.isFinite(p.y) ? (
                      <DataLabel x={p.x + p.width / 2} y={p.y} text={capText} surface={c.surface} />
                    ) : null
                  }
                />
              ) : null}
            </Bar>
          ))}
        </BarChart>
      </ResponsiveContainer>
      <ColumnHits
        n={n}
        active={active}
        setActive={setActive}
        selected={selected}
        onPick={onColumnClick}
        hrefOf={hrefFor}
        labelOf={labelOf}
        label={ariaLabel}
      />
      {active !== null && active < n ? (
        <div className="hj-chart-tip-at" style={tipStyle(active, n)}>
          <ChartTip
            title={labels[active]}
            format={fmt}
            rows={series.map((s, k) => ({ label: s.label, value: s.values[active] ?? null, color: colors[k] }))}
          />
        </div>
      ) : null}
    </div>
  );
}

function LineTip({ active, payload, label, format, colors }) {
  if (!active || !payload?.length) return null;
  return (
    <ChartTip
      title={label}
      format={format}
      rows={payload.map((p, k) => ({ label: p.name, value: p.value ?? null, color: colors[p.dataKey] ?? colors[k] }))}
    />
  );
}

/**
 * Lines over time, with a crosshair readout that lists every series (pointer, or the arrow keys once the chart has
 * focus). A single series gets a soft wash under its line; several stay plain lines so they never muddy each other.
 * A month without a value is a gap, and a value with no neighbours still shows as a point.
 */
export function LineChart({ labels, series, height = 220, suffix = '', format, ariaLabel }) {
  const c = useVizColors();
  const still = useReducedMotion();
  const uid = useId().replace(/[^a-zA-Z0-9]/g, '');
  const fmt = format ?? ((v) => `${v.toLocaleString('en-US')}${suffix}`);
  const colors = series.map((s, k) => s.color ?? c.series[k % c.series.length]);
  const colorByKey = Object.fromEntries(series.map((s, k) => [s.key, colors[k]]));
  const data = labels.map((label, i) => {
    const row = { label };
    for (const s of series) row[s.key] = s.values[i] ?? null;
    return row;
  });
  const all = series.flatMap((s) => s.values.filter((v) => v !== null && v !== undefined));
  const scale = niceScale(Math.max(0, ...all), { integer: all.every((v) => Number.isInteger(v)) });
  const wash = series.length === 1;
  const few = labels.length <= 14;
  // A single line writes its latest value at its end, above the point, or below it when the line comes down into it
  // (so the label clears the line) unless the point sits near the baseline.
  const end = wash ? series[0].values.findLastIndex((v) => v !== null && v !== undefined) : -1;
  const endBelow = end > 0 && (series[0].values[end - 1] ?? -Infinity) > series[0].values[end] && series[0].values[end] / scale.top > 0.25;
  return (
    <div className="hj-chart" style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={MARGIN} title={ariaLabel}>
          <defs>
            {colors.map((color, k) => (
              <linearGradient key={k} id={`${uid}w${k}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0" stopColor={color} stopOpacity={0.24} />
                <stop offset="1" stopColor={color} stopOpacity={0} />
              </linearGradient>
            ))}
          </defs>
          <CartesianGrid vertical={false} stroke={c.grid} />
          <XAxis
            dataKey="label"
            height={AXIS_H}
            tickLine={false}
            axisLine={false}
            tick={TICK}
            interval="preserveStartEnd"
            minTickGap={10}
            padding={{ left: 14, right: 14 }}
          />
          <YAxis
            width={AXIS_W}
            domain={[0, scale.top]}
            ticks={scale.ticks}
            tickLine={false}
            axisLine={false}
            tick={TICK}
            tickFormatter={(t) => `${compact(t)}${suffix && t !== 0 ? suffix : ''}`}
          />
          <Tooltip
            content={<LineTip format={fmt} colors={colorByKey} />}
            cursor={{ stroke: 'var(--hj-line-strong)', strokeWidth: 1 }}
            isAnimationActive={false}
            offset={14}
            wrapperStyle={{ outline: 'none', zIndex: 3 }}
          />
          {series.map((s, k) => (
            <Area
              key={s.key}
              type="monotone"
              dataKey={s.key}
              name={s.label}
              stroke={colors[k]}
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
              fill={wash ? `url(#${uid}w${k})` : 'none'}
              fillOpacity={1}
              connectNulls={false}
              isAnimationActive={!still}
              animationDuration={640}
              activeDot={{ r: 5, fill: colors[k], stroke: c.surface, strokeWidth: 2 }}
              dot={({ cx, cy, index }) => {
                const v = s.values[index];
                const lone = (s.values[index - 1] ?? null) === null && (s.values[index + 1] ?? null) === null;
                if (v === null || v === undefined || cy === null || cy === undefined || !(few || lone || index === end))
                  return <g key={index} />;
                return <circle key={index} cx={cx} cy={cy} r={4} fill={colors[k]} stroke={c.surface} strokeWidth={2} />;
              }}
            >
              {end >= 0 ? (
                <LabelList
                  dataKey={s.key}
                  content={(p) =>
                    p.index === end && Number.isFinite(p.y) ? (
                      <DataLabel x={p.x} y={p.y} text={fmt(series[0].values[end])} surface={c.surface} below={endBelow} />
                    ) : null
                  }
                />
              ) : null}
            </Area>
          ))}
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

/**
 * Part of a whole for a few categories: a ring with a gap between its segments, the total in the middle, and a list
 * that names every part with its count and share. Pointing at a segment or its row brings that part forward.
 */
export function Donut({ data, size = 160, centerLabel, ariaLabel }) {
  const c = useVizColors();
  const still = useReducedMotion();
  const [hover, setHover] = useState(null);
  const total = data.reduce((sum, d) => sum + d.count, 0);
  const parts = data.map((d, i) => ({ ...d, i })).filter((d) => d.count > 0);
  const colorOf = (i) => c.series[i % c.series.length];
  return (
    <Group gap="lg" wrap="wrap" align="center">
      <div className="hj-chart hj-donut" style={{ width: size, height: size, flex: 'none' }} role="img" aria-label={ariaLabel}>
        <PieChart width={size} height={size} accessibilityLayer={false}>
          <Pie
            data={parts.length ? parts : [{ label: '', count: 1, i: -1 }]}
            dataKey="count"
            nameKey="label"
            cx="50%"
            cy="50%"
            innerRadius={size * 0.34}
            outerRadius={size * 0.47}
            startAngle={90}
            endAngle={-270}
            paddingAngle={parts.length > 1 ? 2.5 : 0}
            cornerRadius={parts.length > 1 ? 4 : 0}
            stroke="none"
            isAnimationActive={!still}
            animationDuration={640}
            onMouseEnter={(_, idx) => setHover(parts[idx]?.i ?? null)}
            onMouseLeave={() => setHover(null)}
          >
            {(parts.length ? parts : [{ i: -1 }]).map((d) => (
              <Cell key={d.i} fill={d.i < 0 ? 'var(--hj-fill)' : colorOf(d.i)} opacity={hover === null || hover === d.i ? 1 : 0.35} />
            ))}
          </Pie>
        </PieChart>
        <div className="hj-donut-center">
          <b>{hover !== null ? data[hover].count : total}</b>
          <span>{hover !== null ? data[hover].label : centerLabel}</span>
        </div>
      </div>
      <Stack gap={6} style={{ flex: 1, minWidth: 140 }}>
        {data.map((d, i) => (
          <Group
            key={d.label}
            gap={8}
            wrap="nowrap"
            onMouseEnter={() => setHover(i)}
            onMouseLeave={() => setHover(null)}
            style={{ opacity: hover === null || hover === i ? 1 : 0.55 }}
          >
            <span aria-hidden style={{ width: 8, height: 8, borderRadius: 3, background: colorOf(i), flex: 'none' }} />
            <Text size="sm" style={{ flex: 1 }}>
              {d.label}
            </Text>
            <Text size="sm" fw={600} className="num">
              {d.count}
            </Text>
            <Text size="xs" c="dimmed" w={36} ta="right" className="num">
              {total ? `${Math.round((d.count / total) * 100)}%` : '—'}
            </Text>
          </Group>
        ))}
      </Stack>
    </Group>
  );
}

/**
 * Ranked categories as thin horizontal bars, the value written at the end of each row. A row with `to` (a path with
 * its filters) is a link to the records it counts (audit 03 §4). The link is named by what it shows, the label and the
 * value (WCAG 2.5.3), then `linkHint(row)` for screen readers ("people. Open the list").
 */
export function HBars({ data, format, color, max: maxRows = 10, linkHint }) {
  const c = useVizColors();
  const rows = data.slice(0, maxRows);
  const max = Math.max(1, ...rows.map((d) => d.value));
  const fmt = format ?? ((n) => n.toLocaleString('en-US'));
  return (
    <Stack gap={10}>
      {rows.map((d) => {
        const body = (
          <>
            <Group justify="space-between" gap="xs" wrap="nowrap" align="flex-start" mb={5}>
              <Text size="sm" c={d.to ? 'var(--mantine-color-anchor)' : undefined} style={{ minWidth: 0, overflowWrap: 'anywhere' }}>
                {d.label}
              </Text>
              <Text size="sm" fw={600} className="num" style={{ flex: 'none' }}>
                {fmt(d.value)}
              </Text>
            </Group>
            <div className="hj-hbar">
              {d.value > 0 ? <div style={{ width: `${Math.max(1.5, (d.value / max) * 100)}%`, background: color ?? c.series[0] }} /> : null}
            </div>
            {d.to && linkHint ? <span className="hj-visually-hidden">, {linkHint(d)}</span> : null}
          </>
        );
        return d.to ? (
          <Anchor
            key={d.label}
            component={Link}
            to={d.to}
            underline="never"
            c="inherit"
            display="block"
            className="hj-hbar-link"
            title={`${d.label}: ${fmt(d.value)}`}
          >
            {body}
          </Anchor>
        ) : (
          <div key={d.label} title={`${d.label}: ${fmt(d.value)}`}>
            {body}
          </div>
        );
      })}
      {data.length > maxRows ? (
        <Text size="xs" c="dimmed">
          and {data.length - maxRows} more (see the table view)
        </Text>
      ) : null}
    </Stack>
  );
}
