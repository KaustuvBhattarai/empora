import {
  Accordion,
  ActionIcon,
  Button,
  Group,
  Paper,
  SegmentedControl,
  Select,
  Stack,
  Table,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { IconPencil, IconPlus, IconSend, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';
import { Drawer } from '@/components/Panel';
import { people } from '../../api/people';
import { DateField } from '../../components/BsDatePicker';
import { EmptyState } from '../../components/EmptyState';
import { SectionTitle } from '../../components/PageHeader';
import { fmtAd, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const KIND_LABEL = { knowledge: 'Knowledge', skill: 'Skills', ability: 'Abilities' };
const Body = ({ children }) => (
  <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
    {children}
  </Text>
);
const dates = (r) => `${fmtAd(r.startDate)} to ${r.endDate ? fmtAd(r.endDate) : 'open'}`;

/**
 * Rigo's Profile › Job Description (CH-19): the current JD of the person's designation, their KSAs, old JDs and
 * additional responsibilities, current or past. HR gives, sends and ends responsibilities; the employee and their
 * manager see the sent ones.
 */
export function EmployeeJobTab({ employeeId, compact = false }) {
  const q = useQuery(() => people.job(employeeId), [employeeId]);
  const [view, setView] = useState('current');
  const [edit, setEdit] = useState(null);
  const [busy, setBusy] = useState(false);
  const d = q.data;
  const resps = (d?.responsibilities ?? []).filter((r) => (view === 'current' ? r.current || r.upcoming : !r.current && !r.upcoming));
  const ksaKinds = ['knowledge', 'skill', 'ability'].filter((k) => (d?.ksas ?? []).some((x) => x.kind === k));
  const jdOptions = d?.current ? [{ value: d.current.id, label: `Current JD (version ${d.current.version})` }] : [];

  const act = async (fn, ok) => {
    setBusy(true);
    try {
      await fn();
      toast.ok(ok);
      setEdit(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const save = () => {
    const b = {
      title: edit.title.trim(),
      body: edit.body?.trim() || null,
      startDate: edit.startDate,
      endDate: edit.endDate || null,
      jobDescriptionId: edit.jobDescriptionId || null,
    };
    return act(
      () => (edit.id ? people.updateResponsibility(employeeId, edit.id, b) : people.addResponsibility(employeeId, b)),
      edit.id ? 'Responsibility saved.' : 'Responsibility added as a draft. Send it when it is ready.',
    );
  };

  if (q.error)
    return compact ? null : <EmptyState compact title="Job description not available" hint={String(q.error.message ?? q.error)} />;
  // On the employee's own profile only what there is shows; with nothing at all, nothing does.
  if (compact && (!d || (!d.current && !d.ksas.length && !d.responsibilities.length))) return null;
  return (
    <Stack gap="xl">
      <Paper withBorder p="lg" hidden={compact && !d?.current}>
        <SectionTitle
          hint={
            d?.current
              ? `${d.designation}: version ${d.current.version}, published ${fmtAd(d.current.publishedOn)}`
              : d?.designation
                ? `${d.designation} has no published job description.`
                : 'No designation on the record.'
          }
        >
          Job description
        </SectionTitle>
        {d?.current ? <Body>{d.current.body}</Body> : null}
        {!compact && d?.old?.length ? (
          <Accordion variant="separated" mt="md">
            {d.old.map((j) => (
              <Accordion.Item key={j.id} value={j.id}>
                <Accordion.Control>{`Old JD: version ${j.version}, published ${fmtAd(j.publishedOn)}`}</Accordion.Control>
                <Accordion.Panel>
                  <Body>{j.body}</Body>
                </Accordion.Panel>
              </Accordion.Item>
            ))}
          </Accordion>
        ) : null}
      </Paper>

      <Paper withBorder p="lg" hidden={compact && !ksaKinds.length}>
        <SectionTitle hint="The knowledge, skills and abilities expected in this designation.">KSA</SectionTitle>
        {ksaKinds.length ? (
          <Stack gap="md" mt="sm">
            {ksaKinds.map((k) => (
              <div key={k}>
                <Text size="sm" fw={600}>
                  {KIND_LABEL[k]}
                </Text>
                {d.ksas
                  .filter((x) => x.kind === k)
                  .map((x) => (
                    <Text key={x.id} size="sm">
                      {x.statement}
                      {x.group ? (
                        <Text span size="xs" c="dimmed">
                          {` · ${x.group}`}
                        </Text>
                      ) : null}
                    </Text>
                  ))}
              </div>
            ))}
          </Stack>
        ) : (
          <Text size="sm" c="dimmed" mt="xs">
            No KSA statements for this designation yet.
          </Text>
        )}
      </Paper>

      <Paper withBorder p="lg" hidden={compact && !d?.responsibilities.length}>
        <SectionTitle
          hint={d?.canEdit ? 'Duties given for a time. The employee sees one once it is sent.' : 'Duties given to you for a time.'}
          actions={
            <Group gap="xs">
              <SegmentedControl
                size="xs"
                value={view}
                onChange={setView}
                data={[
                  { value: 'current', label: 'Current' },
                  { value: 'history', label: 'History' },
                ]}
              />
              {d?.canEdit ? (
                <Button
                  size="xs"
                  leftSection={<IconPlus size={14} stroke={1.6} />}
                  onClick={() => setEdit({ title: '', body: '', startDate: todayNpt(), endDate: null, jobDescriptionId: null })}
                >
                  Add
                </Button>
              ) : null}
            </Group>
          }
        >
          Additional responsibility
        </SectionTitle>
        {resps.length ? (
          <Table.ScrollContainer minWidth={520} mt="sm">
            <Table>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Responsibility</Table.Th>
                  <Table.Th>Dates</Table.Th>
                  {d?.canEdit ? <Table.Th>State</Table.Th> : null}
                  {d?.canEdit ? <Table.Th /> : null}
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {resps.map((r) => (
                  <Table.Tr key={r.id}>
                    <Table.Td>
                      <Text size="sm" fw={500}>
                        {r.title}
                      </Text>
                      {r.body ? (
                        <Text size="xs" c="dimmed" style={{ whiteSpace: 'pre-wrap' }}>
                          {r.body}
                        </Text>
                      ) : null}
                    </Table.Td>
                    <Table.Td>{dates(r)}</Table.Td>
                    {d?.canEdit ? (
                      <Table.Td>
                        <Text size="sm" c="dimmed">
                          {r.status === 'sent' ? `Sent ${fmtAd(r.sentAt)}` : 'Draft'}
                        </Text>
                      </Table.Td>
                    ) : null}
                    {d?.canEdit ? (
                      <Table.Td>
                        <Group gap={4} justify="flex-end" wrap="nowrap">
                          {r.status === 'draft' ? (
                            <Button
                              size="compact-xs"
                              variant="subtle"
                              leftSection={<IconSend size={12} />}
                              disabled={busy}
                              onClick={() => act(() => people.sendResponsibility(employeeId, r.id), 'Sent. It now shows on their profile.')}
                            >
                              Send
                            </Button>
                          ) : null}
                          <ActionIcon variant="subtle" color="gray" aria-label="Edit" onClick={() => setEdit({ ...r })}>
                            <IconPencil size={14} />
                          </ActionIcon>
                          {r.status === 'draft' ? (
                            <ActionIcon
                              variant="subtle"
                              color="red"
                              aria-label="Delete draft"
                              onClick={() => act(() => people.deleteResponsibility(employeeId, r.id), 'Draft deleted.')}
                            >
                              <IconTrash size={14} />
                            </ActionIcon>
                          ) : null}
                        </Group>
                      </Table.Td>
                    ) : null}
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        ) : (
          <Text size="sm" c="dimmed" mt="xs">
            {view === 'current' ? 'No current additional responsibility.' : 'Nothing in the history.'}
          </Text>
        )}
      </Paper>

      <Drawer
        opened={!!edit}
        onClose={() => setEdit(null)}
        title={edit?.id ? 'Edit responsibility' : 'Add additional responsibility'}
        size="md"
      >
        {edit ? (
          <Stack>
            <TextInput
              label="Title"
              required
              maxLength={200}
              value={edit.title}
              onChange={(e) => setEdit({ ...edit, title: e.currentTarget.value })}
            />
            <Textarea
              label="What it covers"
              autosize
              minRows={3}
              value={edit.body ?? ''}
              onChange={(e) => setEdit({ ...edit, body: e.currentTarget.value })}
            />
            <Group grow align="flex-end">
              <DateField label="From" value={edit.startDate} onChange={(v) => setEdit({ ...edit, startDate: v })} required />
              <DateField label="Until" value={edit.endDate} onChange={(v) => setEdit({ ...edit, endDate: v })} minDate={edit.startDate} />
            </Group>
            {edit.endDate ? (
              <Button variant="subtle" size="compact-sm" w="fit-content" onClick={() => setEdit({ ...edit, endDate: null })}>
                No end date
              </Button>
            ) : null}
            {jdOptions.length ? (
              <Select
                label="Job description"
                clearable
                data={jdOptions}
                value={edit.jobDescriptionId}
                onChange={(v) => setEdit({ ...edit, jobDescriptionId: v })}
              />
            ) : null}
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setEdit(null)}>
                Cancel
              </Button>
              <Button loading={busy} disabled={!edit.title.trim() || !edit.startDate} onClick={save}>
                Save
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
    </Stack>
  );
}
