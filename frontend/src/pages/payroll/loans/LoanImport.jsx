import { Alert, Button, FileButton, Group, List, Modal, Stack, Text, Textarea } from '@mantine/core';
import { IconUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { ledger } from '../../../api/ledger';
import { DataTable } from '../../../components/DataTable';
import { StatusPill } from '../../../components/StatusBadge';
import { fmtMoney } from '../../../lib/format';
import { toast } from '../../../lib/toast';

const SAMPLE = `Employee code,Head,Amount,Terms,Start,Monthly deduction,Deducted,Remaining,Taken on
E002,Salary Advance Deduction,50000,10,2083-01,5000,20000,30000,2082-12-20`;

/**
 * Load the running loans and advances from Rigo's Loan and Advances register. Empora recovers exactly the remaining
 * balance, at the monthly deduction, from the start month; a row of no amount is kept as Rigo has it. Check first,
 * then load: all rows or none, and a row already loaded is skipped.
 */
export function LoanImport({ opened, onClose, onLoaded }) {
  const [csv, setCsv] = useState('');
  const [check, setCheck] = useState(null);
  const [errors, setErrors] = useState(null);
  const [busy, setBusy] = useState(false);
  const reset = () => {
    setCheck(null);
    setErrors(null);
  };
  const close = () => {
    setCsv('');
    reset();
    onClose();
  };
  const run = async (dryRun) => {
    setBusy(true);
    reset();
    try {
      const r = await ledger.importLoans(csv, dryRun);
      if (dryRun) setCheck(r);
      else {
        toast.ok(`${r.loaded} loaded${r.skipped ? `, ${r.skipped} already there` : ''}.`);
        close();
        onLoaded();
      }
    } catch (e) {
      if (e.details?.errors) setErrors(e.details.errors);
      else toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={close} title="Load from Rigo’s register" size="xl" centered>
      <Stack>
        <Text size="sm" c="dimmed">
          One running loan or advance a row: employee code, head (name or code), amount, terms, start month (2083-01 or Baishakh 2083),
          monthly deduction, deducted, remaining, and optionally taken on (BS date). The remaining balance is what Empora recovers.
        </Text>
        <Group gap="xs">
          <FileButton
            accept=".csv,text/csv"
            onChange={(f) => {
              if (!f) return;
              f.text().then((t) => {
                setCsv(t);
                reset();
              });
            }}
          >
            {(props) => (
              <Button variant="default" leftSection={<IconUpload size={16} stroke={1.6} />} {...props}>
                Choose CSV file
              </Button>
            )}
          </FileButton>
          <Button variant="subtle" onClick={() => setCsv(SAMPLE)}>
            Show an example
          </Button>
        </Group>
        <Textarea
          label="CSV"
          autosize
          minRows={4}
          maxRows={12}
          value={csv}
          onChange={(e) => {
            setCsv(e.currentTarget.value);
            reset();
          }}
          styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)', fontSize: 12 } }}
        />
        {errors ? (
          <Alert color="red" variant="light" title="Nothing was loaded">
            <List size="sm">
              {errors.map((x) => (
                <List.Item key={`${x.row}-${x.message}`}>
                  Row {x.row}: {x.message}
                </List.Item>
              ))}
            </List>
          </Alert>
        ) : null}
        {check ? (
          <Stack gap="xs">
            {check.warnings?.length ? (
              <Alert color="yellow" variant="light">
                <List size="sm">
                  {check.warnings.map((x) => (
                    <List.Item key={`${x.row}-${x.message}`}>
                      Row {x.row}: {x.message}
                    </List.Item>
                  ))}
                </List>
              </Alert>
            ) : null}
            <DataTable
              rows={check.rows}
              rowKey={(r) => r.row}
              columns={[
                { key: 'row', header: 'Row', render: (r) => <span className="num">{r.row}</span> },
                { key: 'empCode', header: 'Employee', render: (r) => r.empCode },
                { key: 'scheme', header: 'Head', render: (r) => r.scheme },
                { key: 'amount', header: 'Amount', align: 'right', render: (r) => <span className="num">{fmtMoney(r.amount)}</span> },
                { key: 'monthly', header: 'Monthly', align: 'right', render: (r) => <span className="num">{fmtMoney(r.monthly)}</span> },
                {
                  key: 'remaining',
                  header: 'Remaining',
                  align: 'right',
                  render: (r) => <span className="num">{fmtMoney(r.remaining)}</span>,
                },
                { key: 'start', header: 'Starts', render: (r) => r.start },
                {
                  key: 'state',
                  header: '',
                  render: (r) => (
                    <StatusPill tone={r.state === 'new' ? 'info' : 'neutral'}>{r.state === 'new' ? 'New' : 'Already loaded'}</StatusPill>
                  ),
                },
              ]}
            />
          </Stack>
        ) : null}
        <Group justify="flex-end">
          <Button variant="default" onClick={close}>
            Cancel
          </Button>
          <Button variant="default" loading={busy} disabled={!csv.trim()} onClick={() => run(true)}>
            Check
          </Button>
          <Button loading={busy} disabled={!check || !check.new} onClick={() => run(false)}>
            {check?.new ? `Load ${check.new}` : 'Load'}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
