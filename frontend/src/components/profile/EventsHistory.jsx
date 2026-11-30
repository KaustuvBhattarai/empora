import { Anchor, SegmentedControl, Text } from '@mantine/core';
import { useId, useState } from 'react';
import { people } from '../../api/people';
import { fmtAd, fmtGregorian } from '../../lib/format';
import { EVENT_TABS, eventsIn, sideLines } from '../../lib/eventsHistory';
import { DataTable } from '../DataTable';

function DateCell({ iso }) {
  if (!iso) return '—';
  return (
    <div className="num">
      <Text size="sm">{fmtAd(iso)}</Text>
      <Text size="xs" c="dimmed">
        {fmtGregorian(iso)}
      </Text>
    </div>
  );
}

function Side({ lines }) {
  if (!lines.length) return '—';
  return (
    <div>
      {lines.map((l) => (
        <Text key={l} size="sm" style={{ overflowWrap: 'anywhere' }}>
          {l}
        </Text>
      ))}
    </div>
  );
}

/**
 * Rigo's Events and History on the employee record (docs/rigo-parity CH-6): tabs Everything, Transfer, Position change,
 * Pay change and Assignment (branch manager and department head appointments, CH-8) over the career events, with
 * Category, Event, Reason, Effective date (BS, AD below), End date, the Before and After of each change and the
 * document HR attached. Recording an event stays with the career story above.
 */
export function EventsHistory({ events, loading, error, onRetry, style }) {
  const titleId = useId();
  const [tab, setTab] = useState('all');
  const rows = eventsIn(events, tab);
  const label = EVENT_TABS.find((t) => t.value === tab).label;
  return (
    <section className="hj-pf-card" style={style} aria-labelledby={titleId}>
      <div className="hj-pf-card-head">
        <div>
          <h2 className="hj-pf-card-title" id={titleId}>
            Events and history
          </h2>
        </div>
      </div>
      <SegmentedControl
        value={tab}
        onChange={setTab}
        aria-label="Which events"
        mb="md"
        data={EVENT_TABS.map((t) => ({ value: t.value, label: t.label }))}
      />
      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        loading={loading && !events}
        error={error}
        onRetry={onRetry}
        emptyTitle={tab === 'all' ? 'No events yet' : `No ${label.toLowerCase()} events`}
        emptyHint="Promotions, transfers and pay changes appear here as they are recorded."
        exportCsv={{ filename: `events-${tab}` }}
        columns={[
          {
            key: 'category',
            header: 'Category',
            sortValue: (r) => r.categoryLabel,
            csv: (r) => r.categoryLabel,
            render: (r) => r.categoryLabel,
          },
          {
            key: 'event',
            header: 'Event',
            sortValue: (r) => r.label,
            csv: (r) => r.label,
            render: (r) => (
              <div>
                <Text size="sm">{r.label}</Text>
                {r.status === 'scheduled' ? (
                  <Text size="xs" c="dimmed">
                    Scheduled
                  </Text>
                ) : null}
              </div>
            ),
          },
          { key: 'reason', header: 'Reason', csv: (r) => r.reason ?? '', render: (r) => r.reason || '—' },
          {
            key: 'effective',
            header: 'Effective date',
            nowrap: true,
            sortValue: (r) => r.effectiveDate,
            csv: (r) => fmtAd(r.effectiveDate),
            render: (r) => <DateCell iso={r.effectiveDate} />,
          },
          {
            key: 'end',
            header: 'End date',
            nowrap: true,
            sortValue: (r) => r.endDate ?? '',
            csv: (r) => (r.endDate ? fmtAd(r.endDate) : ''),
            render: (r) => <DateCell iso={r.endDate} />,
          },
          {
            key: 'before',
            header: 'Before',
            csv: (r) => sideLines(r.changes, 'before').join('; '),
            render: (r) => <Side lines={sideLines(r.changes, 'before')} />,
          },
          {
            key: 'after',
            header: 'After',
            csv: (r) => sideLines(r.changes, 'after').join('; '),
            render: (r) => <Side lines={sideLines(r.changes, 'after')} />,
          },
          {
            key: 'file',
            header: 'Document',
            csv: (r) => r.file?.filename ?? '',
            render: (r) =>
              r.file ? (
                <Anchor
                  href={r.file.url ?? people.eventFileUrl(r.id)}
                  target="_blank"
                  rel="noopener"
                  size="sm"
                  style={{ overflowWrap: 'anywhere' }}
                >
                  {r.file.filename}
                </Anchor>
              ) : (
                '—'
              ),
          },
        ]}
      />
    </section>
  );
}
