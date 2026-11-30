import { Button, Group, SegmentedControl, Skeleton, Stack, Text } from '@mantine/core';
import { IconMapPin } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { dashboard as dashApi } from '../../api';
import { Donut } from '../../components/charts/Charts';
import { ErrorState } from '../../components/feedback';
import { StatTile } from '../../components/overview/StatTile';
import { CornerLink, Tile, TileHead } from '../../components/overview/Tile';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { fmtDateLong, plural, relativeTime } from '../../lib/format';
import { dayOptions, donutParts, pendingLink, tileLink } from '../../lib/leaveTime';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { WhereaboutSheet } from './WhereaboutSheet';

function Counts({ rows }) {
  return (
    <Stack gap={6}>
      {rows.map(([label, n, to]) => (
        <Group key={label} justify="space-between" wrap="nowrap">
          {to ? (
            <Text component={Link} to={to} size="sm">
              {label}
            </Text>
          ) : (
            <Text size="sm">{label}</Text>
          )}
          <Text size="sm" className="num" fw={600}>
            {n}
          </Text>
        </Group>
      ))}
    </Stack>
  );
}

/**
 * RigoHR's Leave & Time dashboard (AT-16): today, yesterday or the day before, as the tiles At Work, On Leave, Absent,
 * On Travel and On Holiday (each opens the Today page for that day), a donut of the same counts with those not
 * calculated, the last contact from a terminal, the requests waiting by type, the month's attendance issues and a
 * "Where is…" sheet for one person's next seven days.
 */
export default function LeaveTimeDashboardPage() {
  const canOpen = useCanOpen();
  const [f, setF] = useUrlFilters({ date: '' });
  const q = useQuery(() => dashApi.leaveTime(f.date || undefined), [f.date]);
  const [where, setWhere] = useState(false);
  const d = q.data;
  const link = (path) => (canOpen(path.split(/[?#]/)[0]) ? path : undefined);
  return (
    <div className="hj-ov-page">
      <PageHeader
        title="Leave & time dashboard"
        subtitle={d ? `${plural(d.headcount, 'employee')} on record · ${fmtDateLong(d.date)}` : 'Who is at work, away or off on a day.'}
        actions={
          <Group gap="xs">
            <Button variant="default" leftSection={<IconMapPin size={16} stroke={1.6} />} onClick={() => setWhere(true)}>
              Where is…
            </Button>
            {link('/attendance') ? (
              <Button component={Link} to={d ? `/attendance?date=${d.date}` : '/attendance'}>
                Daily attendance
              </Button>
            ) : null}
          </Group>
        }
      />
      {q.error ? (
        <ErrorState error={q.error} onRetry={q.reload} />
      ) : !d ? (
        <Skeleton h={320} radius="lg" />
      ) : (
        <div className="hj-ov">
          <section className="hj-ov-section" aria-labelledby="lt-day">
            <SectionTitle
              id="lt-day"
              hint={
                d.lastTerminalContact
                  ? `Last terminal contact ${relativeTime(d.lastTerminalContact)}`
                  : 'No terminal has been in contact yet'
              }
              actions={
                <SegmentedControl
                  data={dayOptions(d.days)}
                  value={d.date}
                  onChange={(v) => setF({ date: v === d.days[0] ? '' : v })}
                  aria-label="Day"
                />
              }
            >
              The day
            </SectionTitle>
            <div className="hj-ov-grid">
              {d.tiles.map((t) => (
                <StatTile key={t.key} label={t.label} value={t.value} to={link(tileLink(t, d.date))} span={{ lg: 2, md: 1 }} />
              ))}
              <StatTile label="Not calculated" value={d.notCalculated} hint="no day worked out yet" span={{ lg: 2, md: 1 }} />
              <Tile span={{ lg: 6, md: 2 }}>
                <TileHead title="The day in parts" subtitle={`${plural(d.headcount, 'employee')} on record`} />
                <Donut data={donutParts(d)} centerLabel="employees" ariaLabel="The day's attendance in parts" />
              </Tile>
              <Tile span={{ lg: 3, md: 1 }}>
                <TileHead title="Pending requests" action={<CornerLink to={link('/approvals')}>Approvals</CornerLink>} />
                <Counts rows={d.pending.map((p) => [p.label, p.count, p.count > 0 ? link(pendingLink(p)) : undefined])} />
              </Tile>
              <Tile span={{ lg: 3, md: 1 }}>
                <TileHead
                  title="Attendance issues"
                  subtitle="This BS month"
                  action={<CornerLink to={link('/attendance/issues')}>Issues</CornerLink>}
                />
                <Counts
                  rows={[
                    ['Employees', d.issues.employees],
                    ['Missing punches', d.issues.missing],
                    ['Absences', d.issues.absent],
                  ]}
                />
              </Tile>
            </div>
          </section>
        </div>
      )}
      {where ? <WhereaboutSheet onClose={() => setWhere(false)} /> : null}
    </div>
  );
}
