import { Button, Group, Paper, Stack, Switch, Text, TextInput } from '@mantine/core';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { SectionTitle } from '../../components/PageHeader';
import { fmtMoney } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

/**
 * Rigo's Tax Adjustment step (PP-12): per payslip, the SST and TDS worked out, an adjustment to each with a reason, and
 * the tax withheld. An adjustment is a one-time input on TDS_ADJ or SST_ADJ; recalculate to apply it.
 */
export function RunTaxPanel({ runId, canEdit, onChanged }) {
  const q = useQuery(() => payApi.runTax(runId), [runId]);
  const [onlyAdjusted, setOnlyAdjusted] = useState(false);
  const [draft, setDraft] = useState({});
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [clearing, setClearing] = useState(false);
  const rows = (q.data?.rows ?? []).filter((r) => !onlyAdjusted || r.adjusted);
  const pending = Object.entries(draft).flatMap(([key, v]) => {
    const [employeeId, componentCode] = key.split('|');
    return v && Number(v) !== 0 ? [{ employeeId, componentCode, amount: String(v), note: reason.trim() }] : [];
  });
  const save = async () => {
    setBusy(true);
    try {
      await payApi.addInputs(runId, pending);
      toast.ok('Tax adjustments added. Recalculate to apply them.');
      setDraft({});
      onChanged?.();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const cell = (r, code) => (
    <TextInput
      size="xs"
      w={110}
      placeholder="±0"
      disabled={!canEdit}
      value={draft[`${r.employeeId}|${code}`] ?? ''}
      onChange={(e) => {
        const v = e.currentTarget.value;
        setDraft((d) => ({ ...d, [`${r.employeeId}|${code}`]: v }));
      }}
    />
  );
  return (
    <Paper withBorder p="md" radius="md">
      <Stack gap="sm">
        <SectionTitle
          hint="Add to or take from this month's SST or TDS after it is worked out. The tax never goes below 0, and later months spread what is left."
          actions={
            <Group gap="xs">
              <Switch label="Only adjusted" checked={onlyAdjusted} onChange={(e) => setOnlyAdjusted(e.currentTarget.checked)} />
              {canEdit ? (
                <Button size="compact-sm" variant="default" color="red" onClick={() => setClearing(true)}>
                  Remove all adjustments
                </Button>
              ) : null}
            </Group>
          }
        >
          Tax adjustment
        </SectionTitle>
        <DataTable
          rows={rows}
          rowKey={(r) => r.employeeId}
          loading={q.loading}
          error={q.error}
          emptyTitle={onlyAdjusted ? 'No adjustments' : 'Not calculated yet'}
          columns={[
            {
              key: 'name',
              header: 'Employee',
              render: (r) => (
                <>
                  <Text size="sm">{r.name}</Text>
                  <Text size="xs" c="dimmed">
                    {r.empCode}
                  </Text>
                </>
              ),
            },
            { key: 'sst', header: 'SST', align: 'right', render: (r) => <span className="num">{fmtMoney(r.sst)}</span> },
            { key: 'tds', header: 'TDS', align: 'right', render: (r) => <span className="num">{fmtMoney(r.tds)}</span> },
            {
              key: 'sstAdj',
              header: 'SST adjustment',
              render: (r) => (Number(r.sstAdjustment) ? <span className="num">{fmtMoney(r.sstAdjustment)}</span> : cell(r, 'SST_ADJ')),
            },
            {
              key: 'tdsAdj',
              header: 'TDS adjustment',
              render: (r) => (Number(r.tdsAdjustment) ? <span className="num">{fmtMoney(r.tdsAdjustment)}</span> : cell(r, 'TDS_ADJ')),
            },
            {
              key: 'adjusted',
              header: 'Adjusted SST and TDS',
              align: 'right',
              render: (r) => (
                <span className="num">
                  {fmtMoney(r.adjustedSst)} / {fmtMoney(r.adjustedTds)}
                </span>
              ),
            },
          ]}
        />
        {pending.length ? (
          <Group align="flex-end">
            <TextInput
              label="Reason"
              required
              placeholder="Why the tax is adjusted"
              value={reason}
              onChange={(e) => setReason(e.currentTarget.value)}
              style={{ flex: 1 }}
            />
            <Button onClick={save} loading={busy} disabled={!reason.trim()}>
              Add {pending.length} {pending.length === 1 ? 'adjustment' : 'adjustments'}
            </Button>
          </Group>
        ) : null}
      </Stack>
      <ConfirmDialog
        opened={clearing}
        title="Remove all tax adjustments"
        message="Every SST and TDS adjustment of this run is removed. Recalculate to restore the calculated tax."
        confirmLabel="Remove all"
        onClose={() => setClearing(false)}
        onConfirm={async () => {
          setClearing(false);
          try {
            const r = await payApi.removeTaxAdjustments(runId);
            toast.ok(`${r.removed} ${r.removed === 1 ? 'adjustment' : 'adjustments'} removed. Recalculate to apply.`);
            onChanged?.();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
    </Paper>
  );
}
