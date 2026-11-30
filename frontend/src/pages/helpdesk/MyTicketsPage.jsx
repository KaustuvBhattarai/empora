import {
  Alert,
  Anchor,
  Badge,
  Button,
  Group,
  Modal,
  Paper,
  SegmentedControl,
  Select,
  Stack,
  Text,
  Textarea,
  TextInput,
  UnstyledButton,
} from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconCompass, IconDoorExit, IconLock, IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { helpdesk } from '../../api/helpdesk';
import { useAuth } from '../../auth/AuthProvider';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, LoadingState } from '../../components/feedback';
import { FileUpload } from '../../components/FileUpload';
import { PageHeader } from '../../components/PageHeader';
import { startTour } from '../../components/tour/tour';
import { relativeTime } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useFeatures } from '../../lib/features';
import { useQuery } from '../../lib/useQuery';
import { TicketBadges, TicketThread } from './TicketThread';

const ICON = { size: 16, stroke: 1.6 };

function NewTicket({ opened, onClose, onCreated }) {
  const cats = useQuery(() => helpdesk.categories(), []);
  const [categoryId, setCategoryId] = useState(null);
  const [subject, setSubject] = useState('');
  const [body, setBody] = useState('');
  const [priority, setPriority] = useState('normal');
  const [files, setFiles] = useState([]);
  const [busy, setBusy] = useState(false);
  const cat = cats.data?.categories.find((c) => c.id === categoryId);
  const submit = async () => {
    if (!categoryId) return;
    setBusy(true);
    try {
      const r = await helpdesk.create({
        categoryId,
        subject: subject.trim(),
        body: body.trim(),
        priority,
        fileIds: files.map((f) => f.id),
      });
      toast.ok(`Ticket #${r.number} raised. We will get back to you.`);
      setSubject('');
      setBody('');
      setFiles([]);
      setCategoryId(null);
      setPriority('normal');
      onCreated(r.id);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title="Ask HR" centered size="lg">
      <Stack>
        <Select
          label="What is it about?"
          placeholder="Choose a topic"
          value={categoryId}
          onChange={setCategoryId}
          allowDeselect={false}
          data={(cats.data?.categories ?? []).filter((c) => c.active).map((c) => ({ value: c.id, label: c.name }))}
        />
        {cat?.description ? (
          <Text size="xs" c="dimmed" mt={-8}>
            {cat.description}
          </Text>
        ) : null}
        {cat?.confidential ? (
          <Alert variant="light" color="grape" icon={<IconLock {...ICON} />}>
            Only HR can see this ticket. Your manager is never shown it.
          </Alert>
        ) : null}
        <TextInput label="Subject" value={subject} onChange={(e) => setSubject(e.currentTarget.value)} maxLength={160} required />
        <Textarea
          label="Details"
          value={body}
          onChange={(e) => setBody(e.currentTarget.value)}
          autosize
          minRows={4}
          maxLength={5000}
          required
        />
        <Group align="flex-end" justify="space-between" wrap="wrap">
          <Stack gap={4}>
            <Text size="sm" fw={500}>
              How urgent?
            </Text>
            <SegmentedControl
              value={priority}
              onChange={(v) => setPriority(v)}
              data={[
                { value: 'low', label: 'Low' },
                { value: 'normal', label: 'Normal' },
                { value: 'high', label: 'High' },
                { value: 'urgent', label: 'Urgent' },
              ]}
            />
          </Stack>
          <Group gap="xs">
            {files.map((f) => (
              <Badge key={f.id} variant="light" color="gray">
                {f.filename}
              </Badge>
            ))}
            {files.length < 5 ? (
              <FileUpload purpose="helpdesk_attachment" value={null} label="Attach" onChange={(f) => f && setFiles([...files, f])} />
            ) : null}
          </Group>
        </Group>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!categoryId || subject.trim().length < 3 || !body.trim()} onClick={submit}>
            Send to HR
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

export default function MyTicketsPage() {
  const { user } = useAuth();
  const { on } = useFeatures();
  const q = useQuery(() => helpdesk.mine(), []);
  const [creating, setCreating] = useState(false);
  const [openId, setOpenId] = useState(null);
  const tickets = q.data?.tickets ?? [];
  const row = (t) => (
    <UnstyledButton
      key={t.id}
      onClick={() => setOpenId(t.id)}
      p="sm"
      style={{ borderRadius: 8, display: 'block', width: '100%' }}
      className="hj-row-hover"
    >
      <Group justify="space-between" wrap="nowrap" gap="sm">
        <div style={{ minWidth: 0 }}>
          <Text size="sm" fw={500} style={{ overflowWrap: 'anywhere' }}>
            {t.subject}
          </Text>
          <Text size="xs" c="dimmed">
            #{t.number}, {t.category_name}, updated {relativeTime(t.updated_at)}
          </Text>
        </div>
        <TicketBadges status={t.status} priority={t.priority} />
      </Group>
    </UnstyledButton>
  );
  return (
    <Stack gap="lg">
      <PageHeader
        title="Help desk"
        subtitle="Ask HR about pay, leave, documents or anything else, and follow the answer here."
        actions={
          <Button leftSection={<IconPlus {...ICON} />} onClick={() => setCreating(true)}>
            Ask HR
          </Button>
        }
      />
      <Alert variant="light" color="grape" icon={<IconLock {...ICON} />}>
        A formal complaint about how you are treated at work?{' '}
        {/* The alert's own text colour, underlined: the brand green on the purple tint was 3.9:1. */}
        <Anchor component={Link} to="/me/help/grievances" size="sm" c="inherit" fw={600} underline="always">
          Raise a grievance
        </Anchor>
        : a committee hears it, never your manager.
      </Alert>
      {q.loading && !q.data ? <LoadingState label="Loading your tickets" lines={3} /> : null}
      {q.error ? <ErrorState title="Could not load your tickets" error={q.error} onRetry={() => void q.reload()} /> : null}
      {!q.loading && !q.error && !tickets.length ? (
        <EmptyState
          title="No questions yet"
          hint="Raise a ticket and HR will answer here. You get a notification when they reply."
          action={{ label: 'Ask HR', onClick: () => setCreating(true) }}
        />
      ) : null}
      {tickets.length ? (
        <Paper withBorder p={4}>
          <Stack gap={0}>{tickets.map(row)}</Stack>
        </Paper>
      ) : null}
      {user?.employeeId && on('lifecycle') ? (
        <Paper withBorder p="md">
          <Group justify="space-between" wrap="wrap" gap="sm">
            <Text size="sm">Leaving the company? Resign, follow your notice and clearance, and see the assets you hold.</Text>
            <Button component={Link} to="/me/help/leaving" size="xs" variant="default" leftSection={<IconDoorExit {...ICON} />}>
              Leaving
            </Button>
          </Group>
        </Paper>
      ) : null}
      {user?.employeeId ? (
        <Paper withBorder p="md">
          <Group justify="space-between" wrap="wrap" gap="sm">
            <Text size="sm">Not sure where things are? A short tour shows how to clock in and where your days, leave and pay live.</Text>
            <Button size="xs" variant="default" leftSection={<IconCompass {...ICON} />} onClick={startTour}>
              Take the tour again
            </Button>
          </Group>
        </Paper>
      ) : null}
      <NewTicket
        opened={creating}
        onClose={() => setCreating(false)}
        onCreated={(id) => {
          setCreating(false);
          void q.reload();
          setOpenId(id);
        }}
      />
      <Drawer opened={!!openId} onClose={() => setOpenId(null)} position="right" size="lg" title={<Text fw={600}>Ticket</Text>}>
        {openId ? (
          <TicketThread
            ticketId={openId}
            onChanged={() => {
              void q.reload();
            }}
          />
        ) : null}
      </Drawer>
    </Stack>
  );
}
