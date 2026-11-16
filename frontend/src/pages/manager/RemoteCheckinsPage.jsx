import { Badge, Box, Button, Group, Modal, Paper, SegmentedControl, SimpleGrid, Stack, Text, UnstyledButton } from '@mantine/core';
import { IconCameraOff, IconHome, IconMapPin, IconMapPinOff, IconPhotoX } from '@tabler/icons-react';
import { useMemo, useState } from 'react';
import { punch as punchApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { EmptyState } from '../../components/EmptyState';
import { StatStrip } from '../../components/Kpi';
import { SectionTitle } from '../../components/PageHeader';
import { addDays, fmtDateLong, fmtTime, todayNpt } from '../../lib/format';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const ICON = { size: 14, stroke: 1.6 };
const dirLabel = (d) => (d === 'in' ? 'Clocked in' : d === 'out' ? 'Clocked out' : 'Punch');

/** One clock-in from home: the photo large enough to recognise someone, with who, when and whether a location came with it. */
function CheckinCard({ p, onOpen }) {
  return (
    <Paper withBorder radius="lg" style={{ overflow: 'hidden' }}>
      <UnstyledButton
        w="100%"
        disabled={!p.photo_id || !!p.photo_purged}
        onClick={() => onOpen(p)}
        aria-label={`Open photo of ${p.name_en}`}
      >
        <Box style={{ aspectRatio: '4 / 3', background: 'var(--hj-surface-2, #eef1ee)', display: 'grid', placeItems: 'center' }}>
          {p.photo_id && !p.photo_purged ? (
            <img
              src={punchApi.photoUrl(p.photo_id)}
              alt={`${p.name_en} at ${fmtTime(p.punched_at)}`}
              loading="lazy"
              style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}
            />
          ) : (
            <Stack gap={4} align="center">
              {p.photo_purged ? (
                <IconPhotoX size={22} stroke={1.5} color="var(--hj-muted)" />
              ) : (
                <IconCameraOff size={22} stroke={1.5} color="var(--hj-muted)" />
              )}
              <Text size="xs" c="dimmed">
                {p.photo_purged ? 'Deleted after retention period' : 'No photo'}
              </Text>
            </Stack>
          )}
        </Box>
      </UnstyledButton>
      <Stack gap={6} p="sm">
        <Group justify="space-between" wrap="nowrap" gap="xs">
          <div style={{ minWidth: 0 }}>
            <Text size="sm" fw={600} truncate>
              {p.name_en}
            </Text>
            <Text size="xs" c="dimmed" truncate>
              {p.emp_code}
              {p.designation ? ` · ${p.designation}` : ''}
            </Text>
          </div>
          <Badge variant="light" color={p.direction === 'in' ? 'green' : 'gray'} style={{ flex: 'none' }}>
            {dirLabel(p.direction)} {fmtTime(p.punched_at)}
          </Badge>
        </Group>
        <Group gap={6} wrap="nowrap">
          {p.location_shared ? <IconMapPin {...ICON} color="var(--hj-ok)" /> : <IconMapPinOff {...ICON} color="var(--hj-warn)" />}
          <Text size="xs" c="dimmed">
            {p.location_shared ? `Location shared${p.accuracy_m ? `, within ${Math.round(p.accuracy_m)} m` : ''}` : 'No location shared'}
          </Text>
        </Group>
        {p.reason ? (
          <Text size="xs" c="dimmed" lineClamp={2}>
            “{p.reason}”
          </Text>
        ) : null}
      </Stack>
    </Paper>
  );
}

// The clock-ins behind the two filtered numbers on the strip.
const SHOW = {
  photo: (p) => p.direction === 'in' && !!p.photo_id && !p.photo_purged,
  noloc: (p) => p.direction === 'in' && !p.location_shared,
};

/**
 * Work-from-home check-ins with photos. Managers see their team, HR the whole company. URL filters: `date` (default
 * today), `span` = day|week, `dir` = in|all and `show` = photo|noloc (set by the numbers on the strip).
 */
export default function RemoteCheckinsPage() {
  const [f, setF] = useUrlFilters({ date: '', span: 'day', dir: 'in', show: '' });
  const [open, setOpen] = useState(null);
  const date = /^\d{4}-\d{2}-\d{2}$/.test(f.date) ? f.date : todayNpt();
  const span = f.span === 'week' ? 'week' : 'day';
  const dir = f.dir === 'all' ? 'all' : 'in';
  const show = SHOW[f.show] ? f.show : '';
  const to = date;
  const from = span === 'week' ? addDays(to, -6) : to;
  const q = useQuery(() => punchApi.remote({ from, to }), [from, to]);
  const all = q.data?.punches ?? [];
  const rows = show ? all.filter(SHOW[show]) : dir === 'in' ? all.filter((p) => p.direction === 'in') : all;
  const byDay = useMemo(() => {
    const m = new Map();
    for (const p of rows) m.set(p.local_date, [...(m.get(p.local_date) ?? []), p]);
    return [...m.entries()];
  }, [rows]);
  const people = new Set(all.map((p) => p.employee_id)).size;
  const withPhoto = all.filter(SHOW.photo).length;
  const noLocation = all.filter(SHOW.noloc).length;
  const busy = q.loading && !all.length;
  const stat = (key, label, value, help) => ({
    key,
    label,
    value: busy ? '—' : value,
    help,
    onClick: () => setF({ show: key === 'people' || show === key ? '' : key }),
    ...(key === 'people' ? {} : { active: show === key }),
  });

  return (
    <Stack gap="lg">
      <SectionTitle
        hint="Everyone who clocked in from home, with the photo taken at clock-in. Photos are encrypted and deleted automatically after the retention period."
        actions={
          <Group gap="xs" wrap="wrap">
            <SegmentedControl
              size="xs"
              value={dir}
              onChange={(v) => setF({ dir: v })}
              data={[
                { value: 'in', label: 'Clock-ins' },
                { value: 'all', label: 'Ins and outs' },
              ]}
            />
            <SegmentedControl
              size="xs"
              value={span}
              onChange={(v) => setF({ span: v })}
              data={[
                { value: 'day', label: 'Day' },
                { value: 'week', label: '7 days' },
              ]}
            />
            <DateField value={date} onChange={(v) => setF({ date: !v || v === todayNpt() ? '' : v })} maxDate={todayNpt()} w={190} />
          </Group>
        }
      >
        Work from home
      </SectionTitle>
      <StatStrip
        stats={[
          stat('people', 'People from home', people, 'Different people who clocked in or out from home in this period. Shows everyone.'),
          stat(
            'photo',
            'Clock-ins with photo',
            withPhoto,
            'Home clock-ins whose photo is still kept (photos are deleted after the retention period).',
          ),
          stat('noloc', 'Without location', noLocation, 'Home clock-ins where the browser did not share a location.'),
        ]}
      />
      {show && !q.loading ? (
        <Text size="sm" c="dimmed">
          Showing {rows.length} {show === 'photo' ? 'clock-ins with a photo' : 'clock-ins without a location'}.{' '}
          <Button variant="subtle" size="compact-sm" onClick={() => setF({ show: '' })}>
            Show all
          </Button>
        </Text>
      ) : null}
      {!q.loading && rows.length === 0 && show ? (
        <EmptyState
          icon={<IconHome size={20} stroke={1.6} />}
          title="No clock-ins match"
          hint="Nothing in this period matches the number you chose. Show all to see every home clock-in."
        />
      ) : !q.loading && rows.length === 0 ? (
        <EmptyState
          icon={<IconHome size={20} stroke={1.6} />}
          title={span === 'day' ? 'Nobody clocked in from home' : 'No home clock-ins this week'}
          hint="When someone clocks in from home their photo appears here. Pick another day to look back."
        />
      ) : (
        byDay.map(([day, list]) => (
          <Stack key={day} gap="sm">
            {span === 'week' ? (
              <Text size="sm" fw={600}>
                {fmtDateLong(day)}{' '}
                <Text span size="sm" c="dimmed" fw={400}>
                  · {list.length}
                </Text>
              </Text>
            ) : null}
            <SimpleGrid cols={{ base: 1, xs: 2, sm: 3, lg: 4 }} spacing="md">
              {list.map((p) => (
                <CheckinCard key={p.punch_id} p={p} onOpen={setOpen} />
              ))}
            </SimpleGrid>
          </Stack>
        ))
      )}
      <Modal
        opened={!!open}
        onClose={() => setOpen(null)}
        centered
        radius="lg"
        size="lg"
        title={
          open
            ? `${open.name_en}, ${dirLabel(open.direction).toLowerCase()} ${fmtTime(open.punched_at)} on ${fmtDateLong(open.local_date)}`
            : ''
        }
      >
        {open?.photo_id ? (
          <img src={punchApi.photoUrl(open.photo_id)} alt={open.name_en} style={{ width: '100%', borderRadius: 12, display: 'block' }} />
        ) : null}
      </Modal>
    </Stack>
  );
}
