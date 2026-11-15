import { Badge, Tooltip } from '@mantine/core';
import { IconAlertTriangle } from '@tabler/icons-react';
import { hiring } from '../../api/hiring';
import { StatusPill } from '../../components/StatusBadge';
import { fmtDateShort, fmtTime } from '../../lib/format';
import { useQuery } from '../../lib/useQuery';

export const ICON = { size: 16, stroke: 1.6 };

/** Nepal calendar date (YYYY-MM-DD) of an instant. */
export function nptDateOf(iso) {
  return new Date(Date.parse(iso) + 345 * 60_000).toISOString().slice(0, 10);
}

/** "27 Ashwin, 11:00" for an instant, in Nepal time and the BS calendar. */
export function fmtWhen(iso) {
  return `${fmtDateShort(nptDateOf(iso))}, ${fmtTime(iso)}`;
}

const EMPTY = { users: [], orgUnits: [], branches: [], shifts: [] };

export function useLookups() {
  const q = useQuery(() => hiring.lookups(), []);
  return q.data ?? EMPTY;
}

const JOB_STATUS = {
  draft: { label: 'Draft', tone: 'neutral' },
  open: { label: 'Open', tone: 'success' },
  closed: { label: 'Closed', tone: 'neutral' },
};
/** A status as a pill with a dot and a word (audit 03 VIS-1); unknown codes read as words, never raw. */
function Pill({ map, status }) {
  const s = map[status] ?? { label: String(status ?? '—').replace(/_/g, ' '), tone: 'neutral' };
  return (
    <StatusPill tone={s.tone} size="sm">
      {s.label}
    </StatusPill>
  );
}
export function JobStatusBadge({ status }) {
  return <Pill map={JOB_STATUS} status={status} />;
}

const REQ_STATUS = {
  pending: { label: 'Waiting for HR', tone: 'warning' },
  approved: { label: 'Approved', tone: 'info' },
  rejected: { label: 'Rejected', tone: 'danger' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
  filled: { label: 'Filled', tone: 'success' },
};
export function RequisitionStatusBadge({ status }) {
  return <Pill map={REQ_STATUS} status={status} />;
}

const APP_STATUS = {
  active: { label: 'In progress', tone: 'info' },
  rejected: { label: 'Not selected', tone: 'neutral' },
  withdrawn: { label: 'Withdrawn', tone: 'neutral' },
  hired: { label: 'Hired', tone: 'success' },
};
export function ApplicationStatusBadge({ status }) {
  return <Pill map={APP_STATUS} status={status} />;
}

const OFFER_STATUS = {
  pending_approval: { label: 'Waiting for approval', tone: 'warning' },
  approved: { label: 'Approved, not answered', tone: 'info' },
  rejected: { label: 'Not approved', tone: 'danger' },
  accepted: { label: 'Accepted', tone: 'success' },
  declined: { label: 'Declined', tone: 'warning' },
  withdrawn: { label: 'Withdrawn', tone: 'neutral' },
};
export function OfferStatusBadge({ status }) {
  return <Pill map={OFFER_STATUS} status={status} />;
}

/** Screening score with the must-have warning; the drawer explains every point. */
export function ScoreBadge({ score, knockedOut }) {
  if (knockedOut) {
    return (
      <Tooltip label="Did not meet a must-have question" withArrow>
        <Badge variant="light" color="red" size="sm" leftSection={<IconAlertTriangle size={11} stroke={1.8} />}>
          {score ?? '—'}
        </Badge>
      </Tooltip>
    );
  }
  if (score === null)
    return (
      <Badge variant="light" color="gray" size="sm">
        No score
      </Badge>
    );
  return (
    <Badge variant="light" color={score >= 75 ? 'teal' : score >= 50 ? 'yellow' : 'gray'} size="sm">
      {score}
    </Badge>
  );
}

/** Open an API-served HTML page or file (offer letter, CV) in a new tab with the session cookie. */
export function openInTab(url) {
  window.open(url, '_blank', 'noopener');
}
