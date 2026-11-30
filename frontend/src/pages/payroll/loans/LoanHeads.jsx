import { Button, Group, Modal, Select, Stack, Text, TextInput } from '@mantine/core';
import { useState } from 'react';
import { ledger } from '../../../api/ledger';
import { DataTable } from '../../../components/DataTable';
import { StatusPill } from '../../../components/StatusBadge';
import { KIND_LABEL } from '../../../lib/loans';
import { toast } from '../../../lib/toast';

const KINDS = Object.entries(KIND_LABEL).map(([value, label]) => ({ value, label }));

/** Rigo's loan and advance heads: each is a deduction line of its own on the payslip and the salary sheet. */
export function LoanHeads({ schemes, loading, error, onChanged }) {
  const [edit, setEdit] = useState(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      if (edit.id) await ledger.updateScheme(edit.id, { name: edit.name.trim() });
      else await ledger.createScheme({ code: edit.code.trim().toUpperCase(), name: edit.name.trim(), kind: edit.kind });
      toast.ok(edit.id ? 'Head renamed.' : 'Head added, with its own deduction line.');
      setEdit(null);
      onChanged();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const toggle = async (s) => {
    try {
      await ledger.updateScheme(s.id, { active: !s.active });
      toast.ok(s.active ? 'Head turned off: no new loans or advances on it.' : 'Head turned on.');
      onChanged();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Stack>
      <Group justify="flex-end">
        <Button variant="default" onClick={() => setEdit({ code: '', name: '', kind: 'advance' })}>
          Add head
        </Button>
      </Group>
      <DataTable
        rows={schemes ?? []}
        rowKey={(s) => s.id}
        loading={loading}
        error={error}
        emptyTitle="No loan or advance heads"
        emptyHint="Add the heads loans and advances are recovered on."
        columns={[
          { key: 'name', header: 'Head', render: (s) => s.name },
          { key: 'code', header: 'Code', render: (s) => <span className="num">{s.code}</span> },
          { key: 'kind', header: 'Calculation', render: (s) => s.kindLabel ?? KIND_LABEL[s.kind] },
          { key: 'loans', header: 'Loans and advances', align: 'right', render: (s) => <span className="num">{s.loans ?? 0}</span> },
          {
            key: 'active',
            header: 'Status',
            render: (s) => <StatusPill tone={s.active ? 'success' : 'neutral'}>{s.active ? 'On' : 'Off'}</StatusPill>,
          },
          {
            key: 'a',
            header: '',
            align: 'right',
            render: (s) => (
              <Group gap={4} justify="flex-end" wrap="nowrap">
                <Button size="xs" variant="default" onClick={() => setEdit({ id: s.id, code: s.code, name: s.name, kind: s.kind })}>
                  Rename
                </Button>
                <Button size="xs" variant="default" onClick={() => toggle(s)}>
                  {s.active ? 'Turn off' : 'Turn on'}
                </Button>
              </Group>
            ),
          },
        ]}
      />
      <Modal opened={!!edit} onClose={() => setEdit(null)} title={edit?.id ? 'Rename head' : 'Add head'} centered>
        {edit ? (
          <Stack>
            {edit.id ? null : (
              <>
                <TextInput
                  label="Code"
                  description="Capital letters and digits, as on the salary sheet (e.g. MEDADV)."
                  required
                  value={edit.code}
                  onChange={(e) => setEdit({ ...edit, code: e.currentTarget.value.toUpperCase() })}
                />
                <Select
                  label="Calculation"
                  data={KINDS}
                  value={edit.kind}
                  onChange={(v) => v && setEdit({ ...edit, kind: v })}
                  allowDeselect={false}
                />
              </>
            )}
            <TextInput label="Name" required value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.currentTarget.value })} />
            <Text size="xs" c="dimmed">
              The name is the payslip line’s name.
            </Text>
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setEdit(null)}>
                Cancel
              </Button>
              <Button
                loading={busy}
                disabled={!edit.name.trim() || (!edit.id && !/^[A-Z][A-Z0-9_]{1,30}$/.test(edit.code.trim()))}
                onClick={save}
              >
                Save
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>
    </Stack>
  );
}
