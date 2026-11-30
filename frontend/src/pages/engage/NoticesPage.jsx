import { Button, Group, Menu, ActionIcon, SegmentedControl, Select, Stack, Text, TextInput } from '@mantine/core';
import { IconCopy, IconDots, IconEye, IconEyeOff, IconPencil, IconPlus, IconSearch } from '@tabler/icons-react';
import { useState } from 'react';
import { engage } from '../../api/engage';
import { DataTable } from '../../components/DataTable';
import { DateField } from '../../components/BsDatePicker';
import { AnnouncementComposer } from '../../components/engage/Composers';
import { PageHeader } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { fmtAd, fmtGregorian, plural } from '../../lib/format';
import { AUDIENCES, STATES, mediumText } from '../../lib/notices';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const AUDIENCE_KIND = { ...Object.fromEntries(AUDIENCES.map((a) => [a.value, a.label])), reports: "A manager's team" };

function dateCell(iso) {
  if (!iso) return '—';
  const d = String(iso).slice(0, 10);
  return (
    <div className="num">
      <Text size="sm">{fmtAd(d)}</Text>
      <Text size="xs" c="dimmed">
        {fmtGregorian(d)}
      </Text>
    </div>
  );
}

/**
 * HR: every notice of the company by state, as Rigo's Notices screen (docs/rigo-parity EV-12): drafts, published and
 * unpublished, with filters. Publishing is the only step that tells anyone; unpublishing takes a notice out of the
 * feed and the sign-in pop-ups; Copy makes a new draft.
 */
export default function NoticesPage() {
  const [f, setFilters] = useUrlFilters({ status: 'published', q: '', from: '', to: '', audience: '' });
  const status = STATES.some((s) => s.value === f.status) ? f.status : 'published';
  const query = { all: '1', limit: 100, status, ...(f.q.trim() ? { q: f.q.trim() } : {}) };
  if (f.from) query.from = f.from;
  if (f.to) query.to = f.to;
  if (f.audience) query.audience = f.audience;
  const key = JSON.stringify(query);
  const q = useQuery(() => engage.announcements(query), [key]);
  const [composer, setComposer] = useState({ open: false, notice: null });
  const [busy, setBusy] = useState(null);
  const rows = q.data?.announcements ?? [];

  const act = async (n, what) => {
    setBusy(n.id);
    try {
      if (what === 'publish') {
        const r = await engage.publishAnnouncement(n.id);
        toast.ok(`Published. ${plural(r.notified, 'person was', 'people were')} told.`);
      } else if (what === 'unpublish') {
        await engage.unpublishAnnouncement(n.id);
        toast.ok('Unpublished. It is no longer in the feed or the sign-in pop-ups.');
      } else {
        await engage.copyAnnouncement(n.id);
        toast.ok('Copied as a draft.');
        setFilters({ status: 'draft' });
      }
      void q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(null);
    }
  };

  return (
    <Stack gap="lg">
      <PageHeader
        title="Notices"
        subtitle="Notices for everyone or for chosen branches, departments, groups, levels or people. Only publishing tells them."
        actions={
          <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setComposer({ open: true, notice: null })}>
            New notice
          </Button>
        }
      />
      <SegmentedControl
        value={status}
        onChange={(v) => setFilters({ status: v })}
        aria-label="State"
        style={{ alignSelf: 'flex-start' }}
        data={STATES.map((s) => ({ value: s.value, label: s.label }))}
      />
      <Group gap="sm" wrap="wrap" align="flex-end">
        <TextInput
          label="Search"
          placeholder="Subject or text"
          leftSection={<IconSearch size={14} />}
          w={220}
          value={f.q}
          onChange={(e) => setFilters({ q: e.currentTarget.value })}
        />
        <DateField label="From" value={f.from || null} onChange={(v) => setFilters({ from: v ?? '' })} clearable w={170} />
        <DateField label="To" value={f.to || null} onChange={(v) => setFilters({ to: v ?? '' })} clearable w={170} />
        <Select
          label="Send to"
          placeholder="Any audience"
          clearable
          w={180}
          value={f.audience || null}
          onChange={(v) => setFilters({ audience: v ?? '' })}
          data={Object.entries(AUDIENCE_KIND).map(([value, label]) => ({ value, label }))}
        />
      </Group>
      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        emptyTitle={`No ${STATES.find((s) => s.value === status).label.toLowerCase()} notices`}
        emptyHint="Change the filters, or write a new notice."
        exportCsv={{ filename: `notices-${status}` }}
        columns={[
          {
            key: 'title',
            header: 'Subject',
            sortValue: (r) => r.title,
            csv: (r) => r.title,
            render: (r) => (
              <Text size="sm" fw={500} style={{ overflowWrap: 'anywhere' }}>
                {r.title}
              </Text>
            ),
          },
          {
            key: 'sent',
            header: 'Sent on',
            nowrap: true,
            sortValue: (r) => r.publishedAt ?? '',
            csv: (r) => (r.publishedAt ? fmtAd(String(r.publishedAt).slice(0, 10)) : ''),
            render: (r) => dateCell(r.publishedAt),
          },
          { key: 'audience', header: 'Audience', csv: (r) => r.audienceLabel, render: (r) => r.audienceLabel },
          { key: 'medium', header: 'Medium', csv: (r) => mediumText(r.channels), render: (r) => mediumText(r.channels) },
          { key: 'by', header: 'Sent by', sortValue: (r) => r.authorName ?? '', csv: (r) => r.authorName, render: (r) => r.authorName },
          {
            key: 'expiry',
            header: 'Expiry',
            nowrap: true,
            sortValue: (r) => r.expiresOn ?? '',
            csv: (r) => (r.expiresOn ? fmtAd(r.expiresOn) : ''),
            render: (r) => dateCell(r.expiresOn),
          },
          {
            key: 'state',
            header: 'State',
            csv: (r) => STATES.find((s) => s.value === r.status)?.label ?? r.status,
            render: (r) => {
              const s = STATES.find((x) => x.value === r.status);
              return <StatusPill tone={s?.tone ?? 'neutral'}>{s?.label ?? r.status}</StatusPill>;
            },
          },
          {
            key: 'actions',
            header: '',
            align: 'right',
            render: (r) => (
              <Menu position="bottom-end" withinPortal>
                <Menu.Target>
                  <ActionIcon variant="subtle" color="gray" aria-label={`Actions for ${r.title}`} loading={busy === r.id}>
                    <IconDots size={16} />
                  </ActionIcon>
                </Menu.Target>
                <Menu.Dropdown>
                  {r.status === 'draft' ? (
                    <Menu.Item leftSection={<IconPencil size={14} />} onClick={() => setComposer({ open: true, notice: r })}>
                      Edit
                    </Menu.Item>
                  ) : null}
                  {r.status === 'published' ? (
                    <Menu.Item leftSection={<IconEyeOff size={14} />} onClick={() => act(r, 'unpublish')}>
                      Unpublish
                    </Menu.Item>
                  ) : (
                    <Menu.Item leftSection={<IconEye size={14} />} onClick={() => act(r, 'publish')}>
                      Publish
                    </Menu.Item>
                  )}
                  <Menu.Item leftSection={<IconCopy size={14} />} onClick={() => act(r, 'copy')}>
                    Copy
                  </Menu.Item>
                </Menu.Dropdown>
              </Menu>
            ),
          },
        ]}
      />
      <AnnouncementComposer
        opened={composer.open}
        notice={composer.notice}
        onClose={() => setComposer({ open: false, notice: null })}
        onDone={() => void q.reload()}
      />
    </Stack>
  );
}
