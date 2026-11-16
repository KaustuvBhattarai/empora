import { useComputedColorScheme } from '@mantine/core';

/**
 * Chart colours (docs/design-system.md, "Charts"). Series identity uses Apple's system colours in one fixed order,
 * never cycled and never tied to the accent a person picks, so "blue is this year" stays true for everyone. The order
 * was chosen with the colour-vision checks of the data-viz method: every neighbouring pair stays apart for protan and
 * deutan readers (worst pair 16.5 in light, 12.3 in dark; the target is 8) and for full-colour readers (23.6 and
 * 15.6; the floor is 15). Dark has its own steps: the bright dark-mode system colours are stepped down so they do not
 * glare on a dark card. In light, orange, mint and cyan are under 3:1 on white, which is why every chart also has a
 * table view (ChartCard).
 *
 * A series that means a state (absent, late) wears the status colours instead, never a slot.
 */
const LIGHT = ['#0088FF', '#FF8D28', '#00C8B3', '#CB30E0', '#FF2D55', '#00C0E8', '#6155F5', '#A16A00'];
const DARK = ['#0091FF', '#DA7505', '#00AB99', '#DB34F2', '#FF375F', '#09A4C9', '#6D7CFF', '#AE9201'];

export function useVizColors() {
  const dark = useComputedColorScheme('light') === 'dark';
  return {
    series: dark ? DARK : LIGHT,
    status: { good: 'var(--hj-success)', warning: 'var(--hj-warning)', danger: 'var(--hj-danger)' },
    grid: 'var(--hj-line-soft)',
    axis: 'var(--hj-line)',
    text: 'var(--mantine-color-text)',
    muted: 'var(--hj-muted)',
    surface: 'var(--hj-surface)',
  };
}

/** Compact axis numbers: 1.2K, 3.4L (lakh) and 1.1Cr (crore) for rupee amounts. */
export function compact(n, money = false) {
  const a = Math.abs(n);
  if (money) {
    if (a >= 1e7) return `${(n / 1e7).toFixed(a >= 1e8 ? 0 : 1)}Cr`;
    if (a >= 1e5) return `${(n / 1e5).toFixed(a >= 1e6 ? 0 : 1)}L`;
    if (a >= 1e3) return `${(n / 1e3).toFixed(0)}K`;
    return String(Math.round(n));
  }
  if (a >= 1e6) return `${(n / 1e6).toFixed(1)}M`;
  if (a >= 1e4) return `${(n / 1e3).toFixed(0)}K`;
  return Number.isInteger(n) ? String(n) : n.toFixed(1);
}

/** A "nice" axis maximum and three evenly spaced ticks above zero. */
export function niceScale(max, { integer = false } = {}) {
  if (!(max > 0)) return { top: 1, ticks: [0, 1] };
  const raw = max / 4;
  const pow = 10 ** Math.floor(Math.log10(raw));
  const nice = [1, 2, 2.5, 5, 10].map((m) => m * pow).find((s) => s >= raw) ?? raw;
  // Counts of people or days get whole-number ticks: an axis of 0, 0.3, 0.5, 0.8, 1 for one joiner reads as nonsense.
  const step = integer ? Math.max(1, nice === 2.5 * pow ? 2 * pow : nice) : nice;
  const top = Math.ceil(max / step) * step;
  const ticks = [];
  for (let t = 0; t <= top + step / 2; t += step) ticks.push(Math.round(t * 1000) / 1000);
  return { top, ticks };
}
