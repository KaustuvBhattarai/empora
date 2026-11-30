import { Alert, Button, Group, Paper, SegmentedControl, Select, Stack, Table, Text } from '@mantine/core';
import { IconDownload, IconFileCheck } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { compliance } from '../../../api/compliance';
import { fmtAd, fmtMoney, fmtTime } from '../../../lib/format';
import { toast } from '../../../lib/toast';
import { useQuery } from '../../../lib/useQuery';
import { ReportTable } from './ReportTable';

const ICON = { size: 16, stroke: 1.6 };
const EMPTY = [];
const MODES = [
  { value: 'bank', label: 'Bank' },
  { value: 'cash', label: 'Cash' },
];

/**
 * Rigo's Salary Transfer Sheet for a locked run: Bank Pay (one bank at a time, account numbers in full in the download
 * and in the stored bank file, last 4 digits on screen) and Cash Pay. Held pay is left out of both and listed on its
 * own, so bank + cash + held = the run's net pay. `q` carries the report filters (branch, department, employee group,
 * one employee); `bank` and `onBank` let the page keep the chosen bank.
 */
export function SalaryTransferSheet({ runId, q = {}, bank: bankProp, onBank, onSaved }) {
  const [mode, setMode] = useState('bank');
  const [ownBank, setOwnBank] = useState(null);
  const bank = (onBank ? bankProp : ownBank) || null;
  const setBank = onBank ?? setOwnBank;
  const { bank: _shared, ...filters } = q;
  const params = { ...filters, mode, ...(mode === 'bank' && bank ? { bank } : {}) };
  const key = JSON.stringify([runId, params]);
  const sheet = useQuery(() => compliance.transfer(runId, params), [key]);
  const files = useQuery(() => compliance.bankFiles(runId), [runId]);
  const [saving, setSaving] = useState(false);
  const data = sheet.data;
  const banks = data?.banks ?? EMPTY;
  // Rigo shows one bank at a time: the first bank until another is chosen.
  useEffect(() => {
    if (mode === 'bank' && banks.length && !banks.some((b) => b.bank === bank)) setBank(banks[0].bank);
  }, [mode, banks, bank, setBank]);
  const held = data?.totals?.held?.count ?? 0;
  const modes = held ? [...MODES, { value: 'held', label: `Held (${held})` }] : MODES;
  const fileName = data?.filename ?? 'salary-transfer.csv';
  const save = async () => {
    setSaving(true);
    try {
      const f = await compliance.makeBankFile(runId, bank);
      toast.ok(`Saved ${f.filename}.`);
      await files.reload();
      onSaved?.(f);
    } catch (e) {
      toast.err(e);
    } finally {
      setSaving(false);
    }
  };
  const t = data?.totals;
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <Group gap="sm" align="flex-end" wrap="wrap">
          <SegmentedControl value={mode} onChange={setMode} data={modes} aria-label="Payment mode" />
          {mode === 'bank' ? (
            <Select
              label="Bank"
              placeholder={banks.length ? undefined : 'Nobody paid by bank'}
              data={banks.map((b) => ({ value: b.bank, label: `${b.bank} (${b.count})` }))}
              value={bank}
              onChange={(v) => v && setBank(v)}
              allowDeselect={false}
              w={190}
            />
          ) : null}
        </Group>
        <Group gap="xs">
          <Button
            variant="default"
            leftSection={<IconDownload {...ICON} />}
            disabled={!data?.rows?.length}
            onClick={() => compliance.transferCsv(runId, params, fileName).catch((e) => toast.err(e))}
          >
            Download
          </Button>
          {mode === 'bank' ? (
            <Button leftSection={<IconFileCheck {...ICON} />} disabled={!bank || !data?.rows?.length} loading={saving} onClick={save}>
              Save bank file
            </Button>
          ) : null}
        </Group>
      </Group>
      {t ? (
        <Text size="sm" c="dimmed">
          Bank {fmtMoney(t.bank.amount, { currency: false })} ({t.bank.count}) · Cash {fmtMoney(t.cash.amount, { currency: false })} (
          {t.cash.count}) · Held {fmtMoney(t.held.amount, { currency: false })} ({t.held.count}) · Net pay{' '}
          {fmtMoney(t.net, { currency: false })}
        </Text>
      ) : null}
      {sheet.error ? (
        <Alert color="red" variant="light">
          {sheet.error}
        </Alert>
      ) : (
        <ReportTable
          result={data}
          empty={
            mode === 'bank' ? 'Nobody in this run is paid by bank' : mode === 'cash' ? 'Nobody in this run is paid in cash' : 'No pay held'
          }
        />
      )}
      {files.data?.files?.length ? (
        <Paper withBorder>
          <Table>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Stored bank file</Table.Th>
                <Table.Th>Bank</Table.Th>
                <Table.Th>Saved</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {files.data.files.map((f) => (
                <Table.Tr key={f.id}>
                  <Table.Td>{f.filename}</Table.Td>
                  <Table.Td>{f.bank}</Table.Td>
                  <Table.Td>
                    {f.createdAt ? `${fmtAd(f.createdAt)} at ${fmtTime(f.createdAt)}` : ''}
                    {f.createdBy ? ` by ${f.createdBy}` : ''}
                  </Table.Td>
                  <Table.Td ta="right">
                    <Button
                      variant="subtle"
                      size="xs"
                      leftSection={<IconDownload {...ICON} />}
                      onClick={() => compliance.bankFile(f.id, f.filename).catch((e) => toast.err(e))}
                    >
                      Download
                    </Button>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Paper>
      ) : null}
      <Text size="xs" c="dimmed">
        On screen an account shows its last 4 digits; the download and the stored bank file have it in full. Every download is recorded in
        the audit log.
      </Text>
    </Stack>
  );
}
