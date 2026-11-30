import {
  Alert,
  Badge,
  Button,
  Group,
  Modal,
  MultiSelect,
  Paper,
  Select,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
  UnstyledButton,
} from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconLock, IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { relations } from '../../api/relations';
import { DateField } from '../../components/BsDatePicker';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, LoadingState } from '../../components/feedback';
import { FileUpload } from '../../components/FileUpload';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { relativeTime, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { GrievanceStatusBadge, GrievanceThread } from './GrievanceThread';

function FileGrievance({ opened, onClose, onCreated }) {
  const [category, setCategory] = useState(null);
  const [subject, setSubject] = useState('');
  const [description, setDescription] = useState('');
  const [concerns, setConcerns] = useState('');
  const [files, setFiles] = useState([]);
  const [exclude, setExclude] = useState([]);
  const [anonymous, setAnonymous] = useState(false);
  const [incidentDate, setIncidentDate] = useState(null);
  const [repeated, setRepeated] = useState(false);
  const [busy, setBusy] = useState(false);
  // The company's grievance types (Rigo's 11 to start with), with their Nepali names.
  const types = useQuery(() => relations.grievanceCategories(), [opened], { enabled: opened });
  const typeOptions = (types.data?.categories ?? []).map((c) => ({
    value: c.code,
    label: c.nameNe ? `${c.nameEn} (${c.nameNe})` : c.nameEn,
  }));
  // Who would handle it (HR and the committee), so anyone the complaint is about can be left out (SEC-C-06).
  const handlers = useQuery(() => relations.grievanceHandlers(), [opened], { enabled: opened });
  const handlerOptions = (handlers.data?.handlers ?? []).map((h) => ({
    value: h.id,
    label: h.committee ? `${h.name} (committee)` : h.name,
  }));
  const submit = async () => {
    if (!category) return;
    setBusy(true);
    try {
      const r = await relations.fileGrievance({
        category,
        subject: subject.trim(),
        description: description.trim(),
        concerns: concerns.trim() || null,
        fileIds: anonymous ? [] : files.map((f) => f.id),
        excludeUserIds: exclude,
        anonymous,
        incidentDate,
        repeated,
      });
      toast.ok(`Grievance G-${r.number} filed. The committee will be in touch.`);
      setCategory(null);
      setSubject('');
      setDescription('');
      setConcerns('');
      setFiles([]);
      setExclude([]);
      setAnonymous(false);
      setIncidentDate(null);
      setRepeated(false);
      onCreated(r.id);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title="Raise a grievance" centered size="lg">
      <Stack>
        <Alert variant="light" color="grape" icon={<IconLock size={16} stroke={1.6} />}>
          Your grievance goes to the grievance committee and HR, never to your manager. It is confidential.
        </Alert>
        <Switch
          label="Stay anonymous"
          description="The committee and HR see “Not disclosed” instead of your name. You still follow it here and get updates. An anonymous report cannot carry attachments, because a file records who added it."
          checked={anonymous}
          onChange={(e) => setAnonymous(e.currentTarget.checked)}
        />
        <Select
          label="Grievance type"
          data={typeOptions}
          value={category}
          onChange={(v) => setCategory(v)}
          allowDeselect={false}
          searchable
          required
          placeholder={types.loading ? 'Loading…' : 'Choose a type'}
        />
        <TextInput label="Subject" value={subject} onChange={(e) => setSubject(e.currentTarget.value)} maxLength={160} required />
        <Textarea
          label="What happened?"
          description="Dates, places and who was there help the committee."
          value={description}
          onChange={(e) => setDescription(e.currentTarget.value)}
          autosize
          minRows={5}
          maxLength={8000}
          required
        />
        <Group gap="md" align="flex-end" wrap="wrap">
          <DateField label="Incident date (optional)" value={incidentDate} onChange={setIncidentDate} maxDate={todayNpt()} clearable />
          <Switch label="Incident repeated?" checked={repeated} onChange={(e) => setRepeated(e.currentTarget.checked)} mb={8} />
        </Group>
        <TextInput
          label="Who or what it concerns (optional)"
          value={concerns}
          onChange={(e) => setConcerns(e.currentTarget.value)}
          maxLength={500}
        />
        <MultiSelect
          label="Keep it away from (optional)"
          description="People who handle grievances. Anyone you choose is not told about it and cannot open it, for example the person it is about. At least one must remain."
          data={handlerOptions}
          value={exclude}
          onChange={setExclude}
          searchable
          clearable
          maxValues={10}
          disabled={!handlerOptions.length}
          placeholder={handlers.loading ? 'Loading…' : handlerOptions.length ? 'Choose people' : 'Nobody to choose'}
        />
        <Group gap="xs">
          {(anonymous ? [] : files).map((f) => (
            <Badge key={f.id} variant="light" color="gray">
              {f.filename}
            </Badge>
          ))}
          {files.length < 5 && !anonymous ? (
            <FileUpload
              purpose="grievance_attachment"
              value={null}
              label="Attach evidence"
              onChange={(f) => f && setFiles([...files, f])}
            />
          ) : null}
        </Group>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!category || !subject.trim() || !description.trim()} onClick={submit}>
            Submit grievance
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

export function GrievanceRow({ g, onOpen, showName }) {
  return (
    <UnstyledButton onClick={onOpen} p="sm" style={{ borderRadius: 8, display: 'block', width: '100%' }} className="hj-row-hover">
      <Group justify="space-between" wrap="nowrap" gap="sm">
        <div style={{ minWidth: 0 }}>
          <Text size="sm" fw={500} style={{ overflowWrap: 'anywhere' }}>
            {g.subject}
          </Text>
          <Text size="xs" c="dimmed">
            G-{g.number}, {g.categoryName}
            {showName && g.employeeName ? `, ${g.employeeName}` : ''}, updated {relativeTime(g.updatedAt)}
          </Text>
        </div>
        <GrievanceStatusBadge status={g.status} />
      </Group>
    </UnstyledButton>
  );
}

/** Employee: raise and follow grievances. Committee members who are not HR also handle cases from here. */
export default function MyGrievancesPage() {
  const q = useQuery(() => relations.grievances('mine'), []);
  const committee = useQuery(() => relations.committee(), []);
  const handle = useQuery(() => relations.grievances('handle'), [committee.data?.isMember], { enabled: !!committee.data?.isMember });
  const [creating, setCreating] = useState(false);
  const [openId, setOpenId] = useState(null);
  const mine = q.data?.grievances ?? [];
  return (
    <Stack gap="lg">
      <PageHeader
        title="Grievances"
        subtitle="Raise a formal complaint about how you are treated at work. A committee hears it, not your manager."
        actions={
          <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setCreating(true)}>
            Raise a grievance
          </Button>
        }
      />
      {q.loading && !q.data ? <LoadingState label="Loading your grievances" lines={2} /> : null}
      {q.error ? <ErrorState title="Could not load your grievances" error={q.error} onRetry={() => void q.reload()} /> : null}
      {!q.loading && !q.error && !mine.length ? (
        <EmptyState
          title="No grievances"
          hint="If something at work is unfair or unsafe, raise it here. Only HR and the grievance committee see it."
          action={{ label: 'Raise a grievance', onClick: () => setCreating(true) }}
        />
      ) : null}
      {mine.length ? (
        <Paper withBorder p={4}>
          <Stack gap={0}>
            {mine.map((g) => (
              <GrievanceRow key={g.id} g={g} onOpen={() => setOpenId(g.id)} />
            ))}
          </Stack>
        </Paper>
      ) : null}
      {committee.data?.isMember ? (
        <div>
          <SectionTitle hint="You are on the grievance committee. Keep these confidential.">Cases for the committee</SectionTitle>
          {handle.error ? (
            <ErrorState compact title="Could not load the committee's cases" error={handle.error} onRetry={() => void handle.reload()} />
          ) : handle.loading && !handle.data ? (
            <LoadingState label="Loading the committee's cases" lines={2} />
          ) : (handle.data?.grievances ?? []).length ? (
            <Paper withBorder p={4}>
              <Stack gap={0}>
                {handle.data.grievances.map((g) => (
                  <GrievanceRow key={g.id} g={g} showName onOpen={() => setOpenId(g.id)} />
                ))}
              </Stack>
            </Paper>
          ) : (
            <EmptyState compact title="No cases" hint="New grievances appear here and you get a notification." />
          )}
        </div>
      ) : null}
      <FileGrievance
        opened={creating}
        onClose={() => setCreating(false)}
        onCreated={(id) => {
          setCreating(false);
          void q.reload();
          setOpenId(id);
        }}
      />
      <Drawer opened={!!openId} onClose={() => setOpenId(null)} position="right" size="lg" title={<Text fw={600}>Grievance</Text>}>
        {openId ? (
          <GrievanceThread
            id={openId}
            onChanged={() => {
              void q.reload();
              void handle.reload();
            }}
          />
        ) : null}
      </Drawer>
    </Stack>
  );
}
