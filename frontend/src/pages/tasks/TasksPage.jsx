import {
  ActionIcon,
  Anchor,
  Avatar,
  Badge,
  Button,
  Checkbox,
  Group,
  Modal,
  MultiSelect,
  Paper,
  ScrollArea,
  SegmentedControl,
  Select,
  Stack,
  Switch,
  Text,
  TextInput,
  Tooltip,
} from '@mantine/core';
import { IconCalendar, IconChecklist, IconMessage, IconPaperclip, IconPlus, IconSettings, IconTrash } from '@tabler/icons-react';
import { useMemo, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { PRIORITY_COLOR, PRIORITY_LABEL, tasks as tasksApi } from '../../api/tasks';
import { DataTable } from '../../components/DataTable';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, LoadingState } from '../../components/feedback';
import { StatStrip } from '../../components/Kpi';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { fmtDateShort, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { TaskDrawer } from './TaskDrawer';
import { PersonAvatar } from '../../components/people/PersonAvatar';

function TaskCard({ t, onOpen, onDragStart }) {
  const today = todayNpt();
  const overdue = !t.completed_at && !!t.due_date && t.due_date < today;
  return (
    <Paper
      withBorder
      radius="md"
      p="sm"
      draggable
      onDragStart={onDragStart}
      onClick={onOpen}
      style={{ cursor: 'pointer' }}
      role="button"
      aria-label={t.title}
      onKeyDown={(e) => {
        if (e.key === 'Enter') onOpen();
      }}
      tabIndex={0}
    >
      <Stack gap={6}>
        <Text size="sm" fw={500} {...(t.completed_at ? { td: 'line-through', c: 'dimmed' } : {})}>
          {t.title}
        </Text>
        {t.labels.length ? (
          <Group gap={4}>
            {t.labels.map((l) => (
              <Badge key={l} size="xs" variant="light" color="gray">
                {l}
              </Badge>
            ))}
          </Group>
        ) : null}
        <Group justify="space-between" wrap="nowrap">
          <Group gap={8} wrap="nowrap">
            {t.priority !== 'normal' ? (
              <Badge size="xs" variant="light" color={PRIORITY_COLOR[t.priority]}>
                {PRIORITY_LABEL[t.priority]}
              </Badge>
            ) : null}
            {t.due_date ? (
              <Group gap={3} wrap="nowrap">
                <IconCalendar size={12} stroke={1.6} {...(overdue ? { color: 'var(--hj-bad)' } : {})} />
                <Text size="xs" c={overdue ? 'red' : 'dimmed'}>
                  {fmtDateShort(t.due_date)}
                </Text>
              </Group>
            ) : null}
            {t.checklist_total ? (
              <Group gap={3} wrap="nowrap">
                <IconChecklist size={12} stroke={1.6} />
                <Text size="xs" c="dimmed">
                  {t.checklist_done}/{t.checklist_total}
                </Text>
              </Group>
            ) : null}
            {t.comments ? (
              <Group gap={3} wrap="nowrap">
                <IconMessage size={12} stroke={1.6} />
                <Text size="xs" c="dimmed">
                  {t.comments}
                </Text>
              </Group>
            ) : null}
            {t.attachments ? <IconPaperclip size={12} stroke={1.6} /> : null}
          </Group>
          <Avatar.Group spacing={6}>
            {t.assignees.slice(0, 3).map((a) => (
              <Tooltip key={a.userId} label={a.name}>
                <PersonAvatar name={a.name} size={22} />
              </Tooltip>
            ))}
          </Avatar.Group>
        </Group>
      </Stack>
    </Paper>
  );
}

function BoardSettings({ board, members, onClose, onSaved }) {
  const [name, setName] = useState(board.name);
  const [cols, setCols] = useState(board.columns);
  const [moveTo, setMoveTo] = useState(null);
  const [memberIds, setMemberIds] = useState(members.map((m) => m.user_id));
  const people = useQuery(() => tasksApi.people(), [], { enabled: board.kind === 'team' });
  const [busy, setBusy] = useState(false);
  const removed = board.columns.filter((c) => !cols.some((x) => x.id === c.id));
  const save = async () => {
    setBusy(true);
    try {
      await tasksApi.updateBoard(board.id, { name, columns: cols, ...(moveTo ? { moveTo } : {}) });
      if (board.kind === 'team') await tasksApi.setMembers(board.id, memberIds);
      toast.ok('Board saved.');
      onSaved();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const options = [
    ...(people.data?.people ?? []).map((p) => ({ value: p.user_id, label: p.name })),
    ...members
      .filter((m) => !(people.data?.people ?? []).some((p) => p.user_id === m.user_id))
      .map((m) => ({ value: m.user_id, label: m.name })),
  ];
  return (
    <Modal opened onClose={onClose} centered size="lg" title={<Text fw={600}>Board settings</Text>}>
      <Stack>
        <TextInput label="Name" value={name} onChange={(e) => setName(e.currentTarget.value)} />
        <div>
          <Text size="sm" fw={500} mb={4}>
            Columns
          </Text>
          <Stack gap={6}>
            {cols.map((c, i) => (
              <Group key={c.id} gap="xs" wrap="nowrap">
                <TextInput
                  style={{ flex: 1 }}
                  value={c.name}
                  onChange={(e) => {
                    const v = e.currentTarget.value;
                    setCols((x) => x.map((y, j) => (j === i ? { ...y, name: v } : y)));
                  }}
                />
                <Checkbox
                  label="Done"
                  checked={c.done}
                  onChange={(e) => {
                    const v = e.currentTarget.checked;
                    setCols((x) => x.map((y, j) => (j === i ? { ...y, done: v } : y)));
                  }}
                />
                <ActionIcon
                  variant="subtle"
                  color="gray"
                  aria-label={`Remove ${c.name}`}
                  disabled={cols.length <= 1}
                  onClick={() => setCols((x) => x.filter((_, j) => j !== i))}
                >
                  <IconTrash size={16} stroke={1.6} />
                </ActionIcon>
              </Group>
            ))}
            {cols.length < 8 ? (
              <Button
                variant="subtle"
                size="xs"
                w="fit-content"
                leftSection={<IconPlus size={14} />}
                onClick={() => setCols((x) => [...x, { id: `col-${Date.now().toString(36).slice(-6)}`, name: 'New column', done: false }])}
              >
                Add column
              </Button>
            ) : null}
          </Stack>
          {removed.length ? (
            <Select
              mt="sm"
              label="Move tasks from removed columns to"
              data={cols.map((c) => ({ value: c.id, label: c.name }))}
              value={moveTo}
              onChange={setMoveTo}
            />
          ) : null}
        </div>
        {board.kind === 'team' ? (
          <MultiSelect
            label="People on this board"
            description="They can see and work on its tasks"
            searchable
            data={options}
            value={memberIds}
            onChange={setMemberIds}
          />
        ) : null}
        <Group justify="space-between">
          {board.kind === 'team' ? (
            <Button
              variant="subtle"
              color="red"
              onClick={async () => {
                try {
                  await tasksApi.updateBoard(board.id, { archived: true });
                  toast.ok('Board archived.');
                  onSaved();
                  onClose();
                } catch (e) {
                  toast.err(e);
                }
              }}
            >
              Archive board
            </Button>
          ) : (
            <span />
          )}
          <Group gap="xs">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button loading={busy} disabled={!cols.some((c) => c.done) || !name.trim()} onClick={save}>
              Save
            </Button>
          </Group>
        </Group>
      </Stack>
    </Modal>
  );
}

/**
 * The board's card filters, the same definitions as the board report's counts (tasks/services.py board_report), so a
 * count opens exactly the cards it counts. In the URL as `filter`, with `assignee` (a person's user id).
 */
const DAY_MS = 86_400_000;
const TASK_FILTERS = {
  open: { label: 'open tasks', test: (t) => !t.completed_at },
  overdue: { label: 'overdue tasks', test: (t, today) => !t.completed_at && !!t.due_date && t.due_date < today },
  done_week: {
    label: 'tasks done in the last 7 days',
    test: (t) => !!t.completed_at && Date.parse(t.completed_at) >= Date.now() - 7 * DAY_MS,
  },
  unassigned: { label: 'open tasks nobody is assigned to', test: (t) => !t.completed_at && !t.assignees.length },
  done: { label: 'done tasks', test: (t) => !!t.completed_at },
};

/** A count in the report table that opens the board filtered to those cards. */
function CountLink({ n, onClick, danger, label }) {
  if (!n)
    return (
      <Text size="sm" className="num" c="dimmed">
        0
      </Text>
    );
  return (
    <Anchor
      component="button"
      type="button"
      size="sm"
      className="num"
      onClick={onClick}
      aria-label={label}
      {...(danger ? { c: 'red' } : {})}
    >
      {n}
    </Anchor>
  );
}

function BoardReport({ boardId, onShow, onOpenTask }) {
  const q = useQuery(() => tasksApi.report(boardId), [boardId]);
  const d = q.data;
  return (
    <Stack gap="lg">
      {q.error && !d ? <ErrorState title="Could not load the board report" error={q.error} onRetry={() => void q.reload()} /> : null}
      {d ? (
        <StatStrip
          label="Board report"
          stats={[
            {
              key: 'open',
              label: 'Open',
              value: d.totals.open,
              help: 'Tasks on this board that are not done yet.',
              ...(d.totals.open ? { onClick: () => onShow({ filter: 'open' }) } : {}),
            },
            {
              key: 'overdue',
              label: 'Overdue',
              value: d.totals.overdue,
              ...(d.totals.overdue ? { tone: 'bad' } : {}),
              help: 'Open tasks whose due date has passed.',
              ...(d.totals.overdue ? { onClick: () => onShow({ filter: 'overdue' }) } : {}),
            },
            {
              key: 'week',
              label: 'Done this week',
              value: d.totals.done_this_week,
              help: 'Tasks completed in the last 7 days.',
              ...(d.totals.done_this_week ? { onClick: () => onShow({ filter: 'done_week' }) } : {}),
            },
            {
              key: 'un',
              label: 'Unassigned',
              value: d.totals.unassigned,
              help: 'Open tasks that nobody is assigned to.',
              ...(d.totals.unassigned ? { onClick: () => onShow({ filter: 'unassigned' }) } : {}),
            },
          ]}
        />
      ) : q.loading ? (
        <LoadingState label="Loading the board report" lines={1} height={88} />
      ) : null}
      <Group gap="xs">
        {(d?.columns ?? []).map((c) => (
          <Badge key={c.id} variant="light" size="lg" color={c.done ? 'teal' : 'gray'}>
            {c.name}: {c.tasks}
          </Badge>
        ))}
      </Group>
      <div>
        <SectionTitle>By person</SectionTitle>
        <DataTable
          rows={d?.assignees ?? []}
          rowKey={(a) => a.user_id}
          loading={q.loading}
          error={q.error}
          emptyTitle="No assigned tasks"
          columns={[
            { key: 'n', header: 'Name', render: (a) => a.name },
            {
              key: 'o',
              header: 'Open',
              align: 'right',
              render: (a) => (
                <CountLink
                  n={a.open}
                  label={`Show the ${a.open} open tasks of ${a.name}`}
                  onClick={() => onShow({ filter: 'open', assignee: a.user_id })}
                />
              ),
            },
            {
              key: 'od',
              header: 'Overdue',
              align: 'right',
              render: (a) => (
                <CountLink
                  n={a.overdue}
                  danger
                  label={`Show the ${a.overdue} overdue tasks of ${a.name}`}
                  onClick={() => onShow({ filter: 'overdue', assignee: a.user_id })}
                />
              ),
            },
            {
              key: 'd',
              header: 'Done',
              align: 'right',
              render: (a) => (
                <CountLink
                  n={a.done}
                  label={`Show the ${a.done} done tasks of ${a.name}`}
                  onClick={() => onShow({ filter: 'done', assignee: a.user_id })}
                />
              ),
            },
          ]}
        />
      </div>
      <div>
        <SectionTitle hint="The 50 that are most overdue. Open one to see it.">Overdue tasks</SectionTitle>
        <DataTable
          rows={d?.overdueTasks ?? []}
          rowKey={(t) => t.id}
          loading={q.loading}
          onRowClick={(t) => onOpenTask(t.id)}
          rowLabel={(t) => `Open ${t.title}`}
          emptyTitle="Nothing overdue"
          columns={[
            { key: 't', header: 'Task', render: (t) => t.title },
            { key: 'due', header: 'Due', render: (t) => fmtDateShort(t.due_date) },
            { key: 'who', header: 'Assigned to', render: (t) => t.assignees.map((a) => a.name).join(', ') || '—' },
          ]}
        />
      </div>
    </Stack>
  );
}

/** Personal and team task boards (study: Tasks): columns, drag-and-drop, checklists, comments, files, and a board report. */
export default function TasksPage() {
  const { boardId } = useParams();
  const nav = useNavigate();
  const boards = useQuery(() => tasksApi.boards(), []);
  const list = boards.data?.boards ?? [];
  const currentId = boardId ?? list.find((b) => b.kind === 'personal')?.id ?? list[0]?.id ?? null;
  const board = useQuery(() => tasksApi.board(currentId), [currentId], { enabled: !!currentId });
  // The view and the card filter are in the URL, so a count in the report opens the board filtered (audit 03 §4).
  const [f, setFilters] = useUrlFilters({ view: 'board', filter: '', assignee: '' });
  const view = f.view === 'report' ? 'report' : 'board';
  const shown = TASK_FILTERS[f.filter] ? f.filter : '';
  const assignee = f.assignee;
  const [open, setOpen] = useState(null);
  const [adding, setAdding] = useState(null);
  const [newTitle, setNewTitle] = useState('');
  const [settings, setSettings] = useState(false);
  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState('');
  const [withReports, setWithReports] = useState(true);
  const [dragId, setDragId] = useState(null);

  const b = board.data;
  const filtering = !!(shown || assignee);
  const visible = useMemo(() => {
    const today = todayNpt();
    return (b?.tasks ?? []).filter(
      (t) => (!shown || TASK_FILTERS[shown].test(t, today)) && (!assignee || t.assignees.some((a) => a.userId === assignee)),
    );
  }, [b, shown, assignee]);
  const byColumn = useMemo(() => {
    const m = new Map();
    for (const c of b?.board.columns ?? []) m.set(c.id, []);
    for (const t of visible) m.get(t.column_id)?.push(t);
    return m;
  }, [b, visible]);
  const assigneeName = assignee ? (b?.tasks ?? []).flatMap((t) => t.assignees).find((a) => a.userId === assignee)?.name : null;
  const reload = async () => {
    await Promise.all([board.reload(), boards.reload()]);
  };
  const add = async (columnId) => {
    const title = newTitle.trim();
    if (!title || !currentId) return;
    try {
      await tasksApi.create(currentId, { title, columnId });
      setNewTitle('');
      setAdding(null);
      await reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const drop = async (columnId) => {
    const id = dragId;
    setDragId(null);
    const t = b?.tasks.find((x) => x.id === id);
    if (!t || t.column_id === columnId) return;
    board.setData(b ? { ...b, tasks: b.tasks.map((x) => (x.id === id ? { ...x, column_id: columnId } : x)) } : b);
    try {
      await tasksApi.update(t.id, { columnId });
      await reload();
    } catch (e) {
      toast.err(e);
      await board.reload();
    }
  };

  return (
    <Stack gap="lg">
      <PageHeader
        title="Tasks"
        subtitle="Your own to-dos, and the boards you share with your team."
        actions={
          <Group gap="xs">
            {list.length ? (
              <Select
                w={240}
                allowDeselect={false}
                value={currentId}
                onChange={(v) => v && nav(`/tasks/${v}`)}
                data={list.map((x) => ({
                  value: x.id,
                  label: `${x.name}${x.kind === 'personal' ? ' (just you)' : ''}${x.open ? ` · ${x.open} open` : ''}`,
                }))}
              />
            ) : null}
            {boards.data?.canCreateTeamBoard ? (
              <Button
                variant="default"
                leftSection={<IconPlus size={16} stroke={1.6} />}
                onClick={() => {
                  setCreating(true);
                  setNewName('');
                }}
              >
                Team board
              </Button>
            ) : null}
            {b && b.access === 'owner' ? (
              <ActionIcon variant="default" size="lg" aria-label="Board settings" onClick={() => setSettings(true)}>
                <IconSettings size={16} stroke={1.6} />
              </ActionIcon>
            ) : null}
          </Group>
        }
      />

      {b ? (
        <>
          <Group justify="space-between">
            <Text size="sm" c="dimmed">
              {b.board.kind === 'personal'
                ? 'Only you can see this board.'
                : `Owned by ${b.ownerName ?? 'someone'}; ${b.members.length} other ${b.members.length === 1 ? 'person' : 'people'} on it.`}
            </Text>
            <SegmentedControl
              size="xs"
              value={view}
              onChange={(v) => setFilters({ view: v })}
              aria-label="View"
              data={[
                { value: 'board', label: 'Board' },
                { value: 'report', label: 'Report' },
              ]}
            />
          </Group>
          {view === 'board' && filtering ? (
            <Group gap="sm" wrap="wrap" role="status">
              <Text size="sm">
                Showing {visible.length} {shown ? TASK_FILTERS[shown].label : visible.length === 1 ? 'task' : 'tasks'}
                {assigneeName ? ` of ${assigneeName}` : ''}.
              </Text>
              <Button size="compact-sm" variant="default" onClick={() => setFilters({ filter: '', assignee: '' })}>
                Show every task
              </Button>
            </Group>
          ) : null}
          {view === 'report' ? (
            <BoardReport
              boardId={b.board.id}
              onShow={(patch) => setFilters({ view: 'board', filter: '', assignee: '', ...patch })}
              onOpenTask={(id) => setOpen(id)}
            />
          ) : (
            // The board is one card; each column is a lane sunk into it, and tasks are cards on the lanes.
            <Paper withBorder p="sm" className="hj-board">
              <ScrollArea type="auto">
                <div className="hj-board-lanes">
                  {b.board.columns.map((c) => {
                    const items = byColumn.get(c.id) ?? [];
                    return (
                      <section
                        key={c.id}
                        className="hj-board-lane"
                        aria-label={c.name}
                        onDragOver={(e) => e.preventDefault()}
                        onDrop={() => void drop(c.id)}
                      >
                        <Group justify="space-between" mb="sm">
                          <Group gap={6}>
                            <Text fw={600} size="sm">
                              {c.name}
                            </Text>
                            <Badge size="sm" variant="light" color={c.done ? 'teal' : 'gray'}>
                              {items.length}
                            </Badge>
                          </Group>
                          <ActionIcon
                            variant="subtle"
                            size="sm"
                            aria-label={`Add a task to ${c.name}`}
                            onClick={() => {
                              setAdding(c.id);
                              setNewTitle('');
                            }}
                          >
                            <IconPlus size={14} />
                          </ActionIcon>
                        </Group>
                        <Stack gap="xs">
                          {adding === c.id ? (
                            <TextInput
                              autoFocus
                              placeholder="Task title, then Enter"
                              value={newTitle}
                              onChange={(e) => setNewTitle(e.currentTarget.value)}
                              onKeyDown={(e) => {
                                if (e.key === 'Enter') void add(c.id);
                                if (e.key === 'Escape') setAdding(null);
                              }}
                              onBlur={() => !newTitle && setAdding(null)}
                            />
                          ) : null}
                          {items.map((t) => (
                            <TaskCard key={t.id} t={t} onOpen={() => setOpen(t.id)} onDragStart={() => setDragId(t.id)} />
                          ))}
                          {!items.length && adding !== c.id ? (
                            <Text size="xs" c="dimmed" ta="center" className="hj-board-empty">
                              {filtering ? 'None here' : 'Drop tasks here'}
                            </Text>
                          ) : null}
                        </Stack>
                      </section>
                    );
                  })}
                </div>
              </ScrollArea>
            </Paper>
          )}
        </>
      ) : boards.error || board.error ? (
        <ErrorState
          title="Could not load your tasks"
          error={boards.error || board.error}
          onRetry={() => void (boards.error ? boards.reload() : board.reload())}
        />
      ) : boards.loading || board.loading ? (
        <LoadingState label="Loading the board" lines={3} height={120} />
      ) : (
        <EmptyState title="No boards yet" hint="Your personal board appears here as soon as it loads." />
      )}

      <TaskDrawer taskId={open} onClose={() => setOpen(null)} onChanged={() => void reload()} />
      {settings && b ? (
        <BoardSettings board={b.board} members={b.members} onClose={() => setSettings(false)} onSaved={() => void reload()} />
      ) : null}
      <Modal opened={creating} onClose={() => setCreating(false)} centered title={<Text fw={600}>New team board</Text>}>
        <Stack>
          <TextInput
            label="Name"
            placeholder="For example: Store opening"
            value={newName}
            onChange={(e) => setNewName(e.currentTarget.value)}
            data-autofocus
          />
          <Switch label="Add the people who report to me" checked={withReports} onChange={(e) => setWithReports(e.currentTarget.checked)} />
          <Text size="xs" c="dimmed">
            You can add or remove people later in the board settings.
          </Text>
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setCreating(false)}>
              Cancel
            </Button>
            <Button
              disabled={!newName.trim()}
              onClick={async () => {
                try {
                  const r = await tasksApi.createBoard({ name: newName.trim(), addMyReports: withReports });
                  setCreating(false);
                  await boards.reload();
                  nav(`/tasks/${r.board.id}`);
                } catch (e) {
                  toast.err(e);
                }
              }}
            >
              Create board
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
