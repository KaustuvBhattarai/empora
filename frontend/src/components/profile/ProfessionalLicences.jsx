import { ActionIcon, Anchor, Button, Group, NumberInput, Paper, Select, Stack, Text, Textarea, TextInput } from '@mantine/core';
import { IconPaperclip, IconPencil, IconPlus, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';
import { documents } from '../../api/documents';
import { fmtAd } from '../../lib/format';
import { daysLeftText, expiryFrom, LICENCE_STATE, VALID_UNITS } from '../../lib/idDocuments';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { DateField } from '../BsDatePicker';
import { ConfirmDialog } from '../ConfirmDialog';
import { DataTable } from '../DataTable';
import { EmployeePicker } from '../EmployeePicker';
import { FileUpload } from '../FileUpload';
import { SectionTitle } from '../PageHeader';
import { Drawer } from '../Panel';
import { StatusPill } from '../StatusBadge';

const blank = (employeeId) => ({
  employeeId: employeeId ?? null,
  typeId: null,
  number: '',
  issuedOn: null,
  validFor: '',
  validUnit: 'year',
  expiresOn: null,
  note: '',
  file: null,
});

const formOf = (row) => ({
  employeeId: row.employeeId,
  typeId: row.typeId,
  number: row.number,
  issuedOn: row.issuedOn,
  validFor: row.validFor ?? '',
  validUnit: row.validUnit ?? 'year',
  expiresOn: row.expiresOn,
  note: row.note ?? '',
  file: null,
});

/** Rigo's "Add Professional License": licence name, number, issue date, valid for, expiry date and the document. */
export function LicenceForm({ row, employeeId, types, onClose, onSaved }) {
  const [f, setF] = useState(() => (row ? formOf(row) : blank(employeeId)));
  const [busy, setBusy] = useState(false);
  const set = (patch) =>
    setF((x) => {
      const next = { ...x, ...patch };
      // The expiry follows the validity unless typed in.
      if ('issuedOn' in patch || 'validFor' in patch || 'validUnit' in patch) {
        const auto = expiryFrom(next.issuedOn, Number(next.validFor) || null, next.validUnit);
        if (auto) next.expiresOn = auto;
      }
      return next;
    });
  const ready = f.employeeId && f.typeId && f.number.trim() && f.issuedOn && f.expiresOn && (row || f.file);
  const save = async () => {
    setBusy(true);
    try {
      const body = {
        employeeId: f.employeeId,
        typeId: f.typeId,
        number: f.number.trim(),
        issuedOn: f.issuedOn,
        validFor: f.validFor === '' ? null : Number(f.validFor),
        validUnit: f.validFor === '' ? null : f.validUnit,
        expiresOn: f.expiresOn,
        note: f.note.trim() || null,
        fileId: f.file?.id ?? null,
      };
      if (row) await documents.updateLicence(row.id, body);
      else await documents.createLicence(body);
      toast.ok(row ? 'Licence saved.' : 'Licence added.');
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const options = types.filter((t) => t.active || t.id === f.typeId).map((t) => ({ value: t.id, label: t.name }));
  return (
    <Drawer opened onClose={onClose} title={row ? 'Edit professional licence' : 'Add professional licence'} size="md">
      <Stack gap="sm">
        {employeeId || row ? null : <EmployeePicker required value={f.employeeId} onChange={(v) => set({ employeeId: v })} />}
        <Select
          label="Licence name"
          required
          searchable
          data={options}
          value={f.typeId}
          onChange={(v) => set({ typeId: v })}
          nothingFoundMessage="Not on the licence list. Add it under Licence list."
          allowDeselect={false}
        />
        <TextInput
          label="Licence number"
          required
          placeholder="As printed on the certificate"
          maxLength={60}
          value={f.number}
          onChange={(e) => set({ number: e.currentTarget.value })}
        />
        <DateField label="Issue date" required value={f.issuedOn} onChange={(v) => set({ issuedOn: v })} />
        <Group grow align="flex-start">
          <NumberInput label="Valid for" min={1} max={100} value={f.validFor} onChange={(v) => set({ validFor: v })} />
          <Select
            label="Duration"
            data={VALID_UNITS}
            value={f.validUnit}
            onChange={(v) => set({ validUnit: v ?? 'year' })}
            allowDeselect={false}
          />
        </Group>
        <DateField
          label="Expiry date"
          required
          value={f.expiresOn}
          onChange={(v) => setF((x) => ({ ...x, expiresOn: v }))}
          description="Reminders go out 30 and 7 days before."
        />
        <div>
          <Text size="sm" fw={500} mb={6}>
            {row ? 'Replace the document' : 'Upload document'}
          </Text>
          <FileUpload purpose="employee_document" value={f.file} onChange={(file) => set({ file })} label="Choose a file" />
        </div>
        <Textarea label="Note" autosize minRows={2} maxLength={500} value={f.note} onChange={(e) => set({ note: e.currentTarget.value })} />
        <Group justify="flex-end" mt="sm">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!ready} onClick={() => void save()}>
            Save
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}

/** The licence's state as a dot and a word, with how far the expiry is. */
export function LicenceState({ row }) {
  const st = LICENCE_STATE[row.state] ?? LICENCE_STATE.no_expiry;
  return (
    <Stack gap={0}>
      <StatusPill tone={st.tone}>{st.label}</StatusPill>
      {row.state === 'expiring' || row.state === 'expired' ? (
        <Text size="xs" c="dimmed">
          {daysLeftText(row.daysLeft)}
        </Text>
      ) : null}
    </Stack>
  );
}

export function LicenceScan({ row }) {
  if (!row.documentId) return '—';
  return (
    <Anchor href={documents.fileUrl(row.documentId)} target="_blank" rel="noreferrer" size="sm">
      <Group gap={4} component="span" wrap="nowrap" style={{ display: 'inline-flex' }}>
        <IconPaperclip size={14} stroke={1.6} />
        Open
      </Group>
    </Anchor>
  );
}

/** The columns both the record card and the register show; `who` adds the employee. */
export function licenceColumns({ who, canEdit, onEdit, onRemove }) {
  return [
    ...(who
      ? [
          {
            key: 'employee',
            header: 'Employee',
            render: (r) => (
              <Stack gap={0}>
                <Text size="sm">{r.employeeName}</Text>
                <Text size="xs" c="dimmed">
                  {r.empCode}
                </Text>
              </Stack>
            ),
            sortValue: (r) => r.employeeName,
            csv: (r) => `${r.employeeName} (${r.empCode})`,
          },
        ]
      : []),
    { key: 'type', header: 'Licence', render: (r) => r.typeName, sortValue: (r) => r.typeName, csv: (r) => r.typeName },
    { key: 'number', header: 'Number', render: (r) => r.number, csv: (r) => r.number },
    { key: 'issued', header: 'Issued', render: (r) => fmtAd(r.issuedOn), csv: (r) => fmtAd(r.issuedOn), nowrap: true },
    {
      key: 'expires',
      header: 'Expires',
      render: (r) => (r.expiresOn ? fmtAd(r.expiresOn) : '—'),
      sortValue: (r) => r.expiresOn ?? '9999',
      csv: (r) => (r.expiresOn ? fmtAd(r.expiresOn) : ''),
      nowrap: true,
    },
    { key: 'state', header: 'Status', render: (r) => <LicenceState row={r} />, csv: (r) => LICENCE_STATE[r.state]?.label ?? '' },
    { key: 'scan', header: 'Document', render: (r) => <LicenceScan row={r} />, csv: false },
    ...(canEdit
      ? [
          {
            key: 'actions',
            header: '',
            csv: false,
            render: (r) => (
              <Group gap={4} justify="flex-end" wrap="nowrap">
                <ActionIcon variant="subtle" color="gray" aria-label="Edit licence" onClick={() => onEdit(r)}>
                  <IconPencil size={16} stroke={1.6} />
                </ActionIcon>
                <ActionIcon variant="subtle" color="gray" aria-label="Remove licence" onClick={() => onRemove(r)}>
                  <IconTrash size={16} stroke={1.6} />
                </ActionIcon>
              </Group>
            ),
          },
        ]
      : []),
  ];
}

/** Add, edit and remove licences, for the record card and the register. */
export function useLicenceEditing(reload) {
  const [editing, setEditing] = useState(null);
  const [removing, setRemoving] = useState(null);
  const types = useQuery(() => documents.licenceTypes(), []);
  const remove = async () => {
    try {
      await documents.removeLicence(removing.id);
      toast.ok('Licence removed. Its document stays in the documents.');
      setRemoving(null);
      void reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const dialogs = (employeeId) => (
    <>
      {editing ? (
        <LicenceForm
          row={editing === 'new' ? null : editing}
          employeeId={employeeId}
          types={types.data?.types ?? []}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            void reload();
          }}
        />
      ) : null}
      <ConfirmDialog
        opened={!!removing}
        title="Remove this licence?"
        message="It leaves the licence register. Its document stays among the person's documents."
        confirmLabel="Remove"
        onConfirm={remove}
        onClose={() => setRemoving(null)}
      />
    </>
  );
  return { setEditing, setRemoving, dialogs, types };
}

/** The person's professional licences on their record (Rigo's Documents, Professional Licenses). */
export function ProfessionalLicences({ employeeId, canEdit, style }) {
  const q = useQuery(() => documents.licences({ employeeId }), [employeeId]);
  const ed = useLicenceEditing(q.reload);
  return (
    <Paper withBorder p="lg" style={style}>
      <SectionTitle
        hint="Licences to practise, with their expiry."
        actions={
          canEdit ? (
            <Button size="compact-sm" variant="subtle" leftSection={<IconPlus size={14} />} onClick={() => ed.setEditing('new')}>
              Add a licence
            </Button>
          ) : null
        }
      >
        Professional licences
      </SectionTitle>
      <DataTable
        rows={q.data?.licences ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        emptyTitle="No professional licences"
        emptyHint="A licence such as an engineering or nursing council registration appears here."
        columns={licenceColumns({ who: false, canEdit, onEdit: ed.setEditing, onRemove: ed.setRemoving })}
      />
      {canEdit ? ed.dialogs(employeeId) : null}
    </Paper>
  );
}
