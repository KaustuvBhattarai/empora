import { Badge, Group } from '@mantine/core';
import { TONES } from '../theme';

/**
 * Status badges (audit 03 VIS-1, VIS-2). A status has one of five tones (success, warning, danger, info, neutral),
 * always a dot and a word so colour is never the only signal, text of at least 4.5:1 in both schemes, and it never
 * clips or shrinks. Categories that are not statuses (an approval type, a leave type) use CategoryBadge instead.
 */
const MAP = {
  Present: { tone: 'success', label: 'Present' },
  Working: { tone: 'success', label: 'Clocked in' },
  Late: { tone: 'warning', label: 'Late' },
  Absent: { tone: 'danger', label: 'Absent' },
  OnLeave: { tone: 'info', label: 'On leave' },
  HalfDayLeave: { tone: 'info', label: 'Half-day leave' },
  HalfDay: { tone: 'warning', label: 'Half day' },
  Holiday: { tone: 'neutral', label: 'Holiday' },
  WeeklyOff: { tone: 'neutral', label: 'Weekly off' },
  Incomplete: { tone: 'warning', label: 'Missing punch' },
  WFH: { tone: 'info', label: 'Work from home' },
  OffShift: { tone: 'neutral', label: 'Off shift' },
  Unscheduled: { tone: 'warning', label: 'No shift' },
  Pending: { tone: 'warning', label: 'Pending' },
  pending: { tone: 'warning', label: 'Pending' },
  approved: { tone: 'success', label: 'Approved' },
  rejected: { tone: 'danger', label: 'Rejected' },
  cancelled: { tone: 'neutral', label: 'Cancelled' },
  detected: { tone: 'warning', label: 'Needs review' },
  posted: { tone: 'success', label: 'Posted' },
  comp_off: { tone: 'info', label: 'Comp-off' },
  active: { tone: 'success', label: 'Active' },
  disabled: { tone: 'danger', label: 'Disabled' },
  exited: { tone: 'neutral', label: 'Exited' },
  draft: { tone: 'neutral', label: 'Draft' },
  preflight_failed: { tone: 'danger', label: 'Blocked' },
  computed: { tone: 'warning', label: 'Calculated' },
  reviewed: { tone: 'info', label: 'Reviewed' },
  approved_run: { tone: 'success', label: 'Approved' },
  locked: { tone: 'success', label: 'Locked' },
  disbursed: { tone: 'success', label: 'Paid' },
  filed: { tone: 'success', label: 'Filed' },
  published: { tone: 'success', label: 'Published' },
  submitted: { tone: 'warning', label: 'Submitted' },
  verified: { tone: 'success', label: 'Verified' },
  online: { tone: 'success', label: 'Online' },
  offline: { tone: 'danger', label: 'Offline' },
  NotComputed: { tone: 'neutral', label: 'Not calculated yet' },
};

/** Older tone names (ok, warn, bad, idle, accent) still work. */
const LEGACY = { ok: 'success', warn: 'warning', bad: 'danger', idle: 'neutral', accent: 'warning', hydro: 'success' };

/** One of the five tones for any tone name, old or new. */
export function normalizeTone(tone) {
  if (!tone) return 'neutral';
  if (TONES[tone]) return tone;
  return LEGACY[tone] ?? 'neutral';
}

/** The text-safe colour of a tone, as a CSS value (dots, icons, small status words). */
export function toneVar(tone) {
  return `var(--hj-${normalizeTone(tone)}-text)`;
}

/** Today's "Incomplete" just means the person has not clocked out yet. */
export function liveStatus(status, opts) {
  if (opts.date === opts.today && status === 'Incomplete' && opts.firstIn && !opts.lastOut) return 'Working';
  return status;
}

export function toneOf(status) {
  return MAP[status]?.tone ?? 'neutral';
}

/** The dot colour of a status (calendars and legends). */
export function toneColor(status) {
  return toneVar(toneOf(status));
}

export function statusLabel(status, _lang = 'en') {
  if (!status) return '—';
  return MAP[status]?.label ?? humanize(status);
}

/** A badge in one of the five tones, with a dot. For statuses that are not in the map. */
export function StatusPill({ tone, children, size = 'md' }) {
  const t = normalizeTone(tone);
  return (
    <Badge
      variant="light"
      color={TONES[t]}
      size={size}
      radius="xl"
      leftSection={<span className="hj-dot" style={{ background: toneVar(t), width: 7, height: 7 }} aria-hidden />}
      styles={{ root: { paddingInline: 8, fontWeight: 500 } }}
    >
      {children}
    </Badge>
  );
}

/** A label that is not a status (an approval type, a module): neutral outline, optional icon. */
export function CategoryBadge({ children, icon, size = 'md' }) {
  return (
    <Badge variant="outline" color="gray" size={size} radius="sm" leftSection={icon ?? null} styles={{ root: { fontWeight: 500 } }}>
      {children}
    </Badge>
  );
}

/** The badge for a known status code; `tone` and `label` override the map. */
export function StatusBadge({ status, late, remote, tone, label }) {
  if (!status && !label) return <StatusPill tone="neutral">—</StatusPill>;
  const m = MAP[status] ?? { tone: 'neutral', label: status ? humanize(status) : '' };
  return (
    <Group gap={4} wrap="wrap" display="inline-flex">
      <StatusPill tone={tone ?? m.tone}>{label ?? m.label}</StatusPill>
      {late && late > 0 ? <StatusPill tone="warning">{`${late} min late`}</StatusPill> : null}
      {remote && status !== 'WFH' ? <StatusPill tone="info">Remote</StatusPill> : null}
    </Group>
  );
}

function humanize(s) {
  const spaced = String(s)
    .replace(/_/g, ' ')
    .replace(/([a-z])([A-Z])/g, '$1 $2')
    .toLowerCase();
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}
