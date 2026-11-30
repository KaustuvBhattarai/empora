import { Button, Group, Modal, Paper, SegmentedControl, Select, Stack, Switch, Text, Textarea } from '@mantine/core';
import { IconBulb } from '@tabler/icons-react';
import { useState } from 'react';
import { settings as settingsApi } from '../../api';
import { engage } from '../../api/engage';
import { categoryLabel } from '../../components/engage/Panels';
import { DateField } from '../../components/BsDatePicker';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, LoadingState } from '../../components/feedback';
import { PageHeader } from '../../components/PageHeader';
import { CategoryBadge, StatusPill } from '../../components/StatusBadge';
import { fmtDate } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const STATUS_TONE = { new: 'warning', reviewed: 'info', answered: 'success', archived: 'neutral' };
const STATUS_LABEL = { new: 'New', reviewed: 'Reviewed', answered: 'Answered', archived: 'Archived' };
const PAGE = 50;

/** Rigo's Voices filters (EV-23): the period, the sender's branch (named feedback only) and whether HR replied. */
const query = (f, status) => ({
  status,
  ...(f.from ? { from: f.from } : {}),
  ...(f.to ? { to: f.to } : {}),
  ...(f.branch ? { branchId: f.branch } : {}),
  ...(f.responded ? { responded: f.responded } : {}),
});

/**
 * HR inbox for the suggestion box (Rigo's Employee Feedback): read, reply, and choose whether the answer is shared
 * with everyone. Suggestions are anonymous unless HR lets employees send one with their name and the employee chooses
 * it (EV-23).
 */
export default function SuggestionsPage() {
  const [f, setFilters] = useUrlFilters({ status: 'open', from: '', to: '', branch: '', responded: '' });
  const status = ['open', 'answered', 'archived'].includes(f.status) ? f.status : 'open';
  const filterKey = JSON.stringify(query(f, status));
  // The server filters by status ('open' is new and reviewed) and says how many match in all, so "To handle" is never
  // only the open ones among the newest few hundred (audit 04 §13 E23). Later pages load with "Show more".
  const q = useQuery(() => engage.suggestions({ ...query(f, status), limit: PAGE }), [filterKey]);
  const settings = useQuery(() => engage.values(), []);
  const branches = useQuery(() => settingsApi.branches(), []);
  const named = settings.data?.namedSuggestions ?? false;
  const setNamed = async (on) => {
    try {
      await engage.saveSettings({ namedSuggestions: on });
      toast.ok(on ? 'Employees can now add their name to a suggestion.' : 'Suggestions are anonymous again.');
      await settings.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const [extra, setExtra] = useState({ after: null, rows: [] });
  const [loadingMore, setLoadingMore] = useState(false);
  const [replying, setReplying] = useState(null);
  const [reply, setReply] = useState('');
  const [share, setShare] = useState(true);
  const [busy, setBusy] = useState(false);
  const list = q.data ? [...q.data.suggestions, ...(extra.after === q.data ? extra.rows : [])] : [];
  const total = q.data?.total ?? list.length;
  const loadMore = async () => {
    const first = q.data;
    setLoadingMore(true);
    try {
      const r = await engage.suggestions({ ...query(f, status), limit: PAGE, offset: list.length });
      setExtra((x) => ({ after: first, rows: [...(x.after === first ? x.rows : []), ...r.suggestions] }));
    } catch (e) {
      toast.err(e, 'Could not load more suggestions');
    } finally {
      setLoadingMore(false);
    }
  };
  const update = async (s, b, ok) => {
    try {
      await engage.updateSuggestion(s.id, b);
      toast.ok(ok);
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <>
      <PageHeader
        title="Suggestions"
        subtitle={
          named
            ? 'Ideas and concerns from employees. A suggestion shows its sender only when they chose to add their name.'
            : 'Anonymous ideas and concerns from employees. Nothing about the sender is stored, only the day it arrived.'
        }
        actions={
          <SegmentedControl
            size="xs"
            value={status}
            onChange={(v) => setFilters({ status: v })}
            aria-label="Which suggestions"
            data={[
              { value: 'open', label: 'To handle' },
              { value: 'answered', label: 'Answered' },
              { value: 'archived', label: 'Archived' },
            ]}
          />
        }
      />
      <Group gap="sm" align="flex-end" wrap="wrap" mb="md">
        <DateField label="From" w={170} value={f.from || null} onChange={(v) => setFilters({ from: v ?? '' })} />
        <DateField label="To" w={170} value={f.to || null} minDate={f.from || undefined} onChange={(v) => setFilters({ to: v ?? '' })} />
        <Select
          label="Branch"
          description={named ? undefined : 'Named feedback only'}
          placeholder="All"
          clearable
          w={180}
          value={f.branch || null}
          onChange={(v) => setFilters({ branch: v ?? '' })}
          data={(branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
        />
        <Select
          label="Replied"
          placeholder="All"
          clearable
          w={140}
          value={f.responded || null}
          onChange={(v) => setFilters({ responded: v ?? '' })}
          data={[
            { value: 'yes', label: 'Replied' },
            { value: 'no', label: 'Not replied' },
          ]}
        />
        {f.from || f.to || f.branch || f.responded ? (
          <Button variant="subtle" size="sm" onClick={() => setFilters({ from: '', to: '', branch: '', responded: '' })}>
            Clear
          </Button>
        ) : null}
        <Switch
          ml="auto"
          label="Employees can add their name"
          description="Off: every suggestion is anonymous."
          checked={named}
          disabled={!settings.data}
          onChange={(e) => void setNamed(e.currentTarget.checked)}
        />
      </Group>
      {q.error ? (
        <ErrorState title="Could not load the suggestions" error={q.error} onRetry={() => void q.reload()} />
      ) : q.loading && !q.data ? (
        <LoadingState label="Loading the suggestions" lines={3} height={96} />
      ) : list.length === 0 ? (
        <EmptyState
          icon={<IconBulb size={20} stroke={1.6} />}
          title={status === 'open' ? 'No suggestions waiting' : 'Nothing here'}
          hint="Employees send suggestions from the Engage page."
        />
      ) : (
        <Stack gap="sm">
          <Text size="xs" c="dimmed" aria-live="polite">
            {list.length < total ? `Showing ${list.length} of ${total}` : `${total} ${total === 1 ? 'suggestion' : 'suggestions'}`}
          </Text>
          {list.map((s) => (
            <Paper key={s.id} withBorder p="md" radius="lg">
              <Group justify="space-between" mb={6} wrap="nowrap">
                <Group gap={6}>
                  <StatusPill tone={STATUS_TONE[s.status ?? 'new']}>{STATUS_LABEL[s.status ?? 'new']}</StatusPill>
                  <CategoryBadge>{categoryLabel(s.category)}</CategoryBadge>
                  {s.isPublic ? <CategoryBadge>Shared</CategoryBadge> : null}
                </Group>
                <Text size="xs" c="dimmed">
                  {s.sender ? `${s.sender.name} (${s.sender.empCode}) · ` : ''}
                  {fmtDate(s.receivedOn)}
                </Text>
              </Group>
              <Text size="sm" style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
                {s.body}
              </Text>
              {s.reply ? (
                <Paper mt="sm" p="sm" radius="md" bg="var(--hj-canvas)">
                  <Text size="xs" c="dimmed" mb={2}>
                    HR reply
                  </Text>
                  <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
                    {s.reply}
                  </Text>
                </Paper>
              ) : null}
              <Group gap="xs" mt="sm">
                <Button
                  size="xs"
                  onClick={() => {
                    setReplying(s);
                    setReply(s.reply ?? '');
                    setShare(s.isPublic ?? true);
                  }}
                >
                  {s.reply ? 'Edit reply' : 'Reply'}
                </Button>
                {s.status === 'new' ? (
                  <Button size="xs" variant="default" onClick={() => void update(s, { status: 'reviewed' }, 'Marked as reviewed.')}>
                    Mark reviewed
                  </Button>
                ) : null}
                {s.status !== 'archived' ? (
                  <Button size="xs" variant="subtle" color="gray" onClick={() => void update(s, { status: 'archived' }, 'Archived.')}>
                    Archive
                  </Button>
                ) : null}
                {s.reply ? (
                  <Button
                    size="xs"
                    variant="subtle"
                    onClick={() => void update(s, { isPublic: !s.isPublic }, s.isPublic ? 'No longer shared.' : 'Shared with everyone.')}
                  >
                    {s.isPublic ? 'Stop sharing' : 'Share with everyone'}
                  </Button>
                ) : null}
              </Group>
            </Paper>
          ))}
          {list.length < total ? (
            <Group justify="center">
              <Button variant="default" loading={loadingMore} onClick={loadMore}>
                Show {Math.min(PAGE, total - list.length)} more
              </Button>
            </Group>
          ) : null}
        </Stack>
      )}
      <Modal opened={!!replying} onClose={() => setReplying(null)} title="Reply to suggestion" centered size="lg">
        <Stack>
          <Text size="sm" c="dimmed" style={{ whiteSpace: 'pre-wrap' }}>
            “{replying?.body}”
          </Text>
          <Textarea
            label="Your reply"
            autosize
            minRows={4}
            maxLength={3000}
            value={reply}
            onChange={(e) => setReply(e.currentTarget.value)}
          />
          <Switch
            label="Share the suggestion and reply with everyone"
            description="Shown on the Engage page under the suggestion box."
            checked={share}
            onChange={(e) => setShare(e.currentTarget.checked)}
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setReplying(null)}>
              Cancel
            </Button>
            <Button
              loading={busy}
              disabled={!reply.trim()}
              onClick={async () => {
                if (!replying) return;
                setBusy(true);
                try {
                  await engage.updateSuggestion(replying.id, { reply: reply.trim(), isPublic: share });
                  toast.ok('Reply saved.');
                  setReplying(null);
                  await q.reload();
                } catch (e) {
                  toast.err(e);
                } finally {
                  setBusy(false);
                }
              }}
            >
              Save reply
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}
