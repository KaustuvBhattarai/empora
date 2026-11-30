import { ActionIcon, Button, Group, Modal, Radio, Stack, Text, Textarea, Tooltip } from '@mantine/core';
import { IconPlus, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';
import { leave as leaveApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { PageHeader } from '../../components/PageHeader';
import { fmtAd } from '../../lib/format';
import { exceptionAppliesTo } from '../../lib/leaveBalances';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const EMPTY = { appliesTo: 'all', employeeId: null, from: null, to: null, note: '' };

/**
 * Sandwich leave exceptions (LV-1), as RigoHR's Sandwich Leave Exception Handling: on these dates no weekly off or
 * holiday is charged as leave by the sandwich rules, inside a leave, next to it or between two leaves. For everyone or
 * one employee. Requests already made keep their days; a new or changed request follows the exceptions.
 */
export default function SandwichExceptionsPage() {
  const [f, setF] = useUrlFilters({ from: '', to: '', employeeId: '' });
  const query = {
    ...(f.from ? { from: f.from } : {}),
    ...(f.to ? { to: f.to } : {}),
    ...(f.employeeId ? { employeeId: f.employeeId } : {}),
  };
  const q = useQuery(() => leaveApi.sandwichExceptions(query), [f.from, f.to, f.employeeId]);
  const [adding, setAdding] = useState(false);
  const [draft, setDraft] = useState(EMPTY);
  const [removing, setRemoving] = useState(null);
  const ready =
    draft.from && draft.to && draft.from <= draft.to && draft.note.trim().length > 0 && (draft.appliesTo === 'all' || draft.employeeId);
  const add = async () => {
    try {
      await leaveApi.addSandwichException({
        from: draft.from,
        to: draft.to,
        note: draft.note.trim(),
        ...(draft.appliesTo === 'employee' ? { employeeId: draft.employeeId } : {}),
      });
      toast.ok('Exception added. New leave requests on these dates charge no day off.');
      setAdding(false);
      setDraft(EMPTY);
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const remove = async () => {
    try {
      await leaveApi.removeSandwichException(removing.id);
      toast.ok('Exception removed.');
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Stack gap="md">
      <PageHeader
        title="Sandwich leave exceptions"
        subtitle="On these dates no weekly off or holiday is charged as leave by the sandwich rules: inside a leave, next to it or between two leaves. Requests already made keep their days."
        actions={
          <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setAdding(true)}>
            Add exception
          </Button>
        }
      />
      <Group gap="xs" wrap="wrap" align="flex-end">
        <DateField label="From" value={f.from || null} onChange={(v) => setF({ from: v || '' })} w={180} />
        <DateField label="To" value={f.to || null} onChange={(v) => setF({ to: v || '' })} w={180} />
        <EmployeePicker
          label="Employee"
          placeholder="Everyone"
          value={f.employeeId || null}
          onChange={(v) => setF({ employeeId: v || '' })}
          clearable
          w={260}
        />
      </Group>
      <DataTable
        rows={q.data?.exceptions ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle="No exceptions"
        emptyHint="Add the dates on which the sandwich rules are skipped, such as a festival week."
        columns={[
          { key: 'who', header: 'Applies to', minWidth: 180, render: (r) => exceptionAppliesTo(r) },
          { key: 'from', header: 'From', nowrap: true, render: (r) => fmtAd(r.from) },
          { key: 'to', header: 'To', nowrap: true, render: (r) => fmtAd(r.to) },
          { key: 'note', header: 'Note', minWidth: 200, render: (r) => r.note },
          {
            key: 'by',
            header: 'Entered by',
            hideOnMobile: true,
            render: (r) => (
              <Stack gap={0}>
                <Text size="sm">{r.enteredBy ?? '—'}</Text>
                <Text size="xs" c="dimmed">
                  {r.createdAt ? fmtAd(r.createdAt) : ''}
                </Text>
              </Stack>
            ),
          },
          {
            key: 'actions',
            header: '',
            align: 'right',
            render: (r) => (
              <Tooltip label="Remove">
                <ActionIcon
                  variant="subtle"
                  color="gray"
                  aria-label={`Remove the exception from ${fmtAd(r.from)}`}
                  onClick={() => setRemoving(r)}
                >
                  <IconTrash size={16} stroke={1.6} />
                </ActionIcon>
              </Tooltip>
            ),
          },
        ]}
      />
      <Modal opened={adding} onClose={() => setAdding(false)} title={<Text fw={600}>Add a sandwich exception</Text>} centered>
        <Stack>
          <Radio.Group label="Applies to" value={draft.appliesTo} onChange={(v) => setDraft((d) => ({ ...d, appliesTo: v }))}>
            <Group mt="xs">
              <Radio value="all" label="Everyone" />
              <Radio value="employee" label="One employee" />
            </Group>
          </Radio.Group>
          {draft.appliesTo === 'employee' ? (
            <EmployeePicker value={draft.employeeId} onChange={(v) => setDraft((d) => ({ ...d, employeeId: v }))} required />
          ) : null}
          <Group grow>
            <DateField label="From" value={draft.from} onChange={(v) => setDraft((d) => ({ ...d, from: v }))} required />
            <DateField label="To" value={draft.to} onChange={(v) => setDraft((d) => ({ ...d, to: v }))} required />
          </Group>
          <Textarea
            label="Note"
            description="Why the rules are skipped, such as the festival"
            required
            autosize
            minRows={2}
            value={draft.note}
            onChange={(e) => {
              const v = e.currentTarget.value;
              setDraft((d) => ({ ...d, note: v }));
            }}
          />
          <Group justify="flex-end" gap="xs">
            <Button variant="default" onClick={() => setAdding(false)}>
              Cancel
            </Button>
            <Button disabled={!ready} onClick={add}>
              Add exception
            </Button>
          </Group>
        </Stack>
      </Modal>
      <ConfirmDialog
        opened={Boolean(removing)}
        title="Remove this exception?"
        message={
          removing
            ? `${exceptionAppliesTo(removing)}, ${fmtAd(removing.from)} to ${fmtAd(removing.to)}. New leave requests on these dates follow the sandwich rules again; requests already made keep their days.`
            : ''
        }
        confirmLabel="Remove"
        onClose={() => setRemoving(null)}
        onConfirm={remove}
      />
    </Stack>
  );
}
