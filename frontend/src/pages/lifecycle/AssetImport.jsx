import { Alert, Button, FileButton, Group, List, Modal, SegmentedControl, Stack, Text, Textarea } from '@mantine/core';
import { IconUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { lifecycle } from '../../api/lifecycle';
import { toast } from '../../lib/toast';

const SAMPLE = `Asset Tag,Asset Name,Asset Type,Serial No,Condition,Purchase Date,Cost,Employee Code,Assigned On
LT-101,Dell Latitude 5440,Laptop,SN-7781,Good,2081-12-18,85000,E001,2082-01-05
PH-022,Nokia 105,Phone,,New,,,,`;

/**
 * Asset import, as Rigo's: one asset a row (tag and name required; type, serial number, condition, purchase date, cost,
 * employee code, assigned on). An asset with an employee code is handed to that person. Check first; the rows with an
 * issue are listed and skipped, the others are imported. A type the company does not have yet is added.
 */
export function AssetImport({ opened, onClose, onLoaded }) {
  const [csv, setCsv] = useState('');
  const [dates, setDates] = useState('bs');
  const [check, setCheck] = useState(null);
  const [busy, setBusy] = useState(false);
  const close = () => {
    setCsv('');
    setCheck(null);
    onClose();
  };
  const run = async (dryRun) => {
    setBusy(true);
    try {
      const r = await lifecycle.importAssets(csv, { dryRun, dates });
      if (dryRun) setCheck(r);
      else {
        toast.ok(`${r.imported} asset${r.imported === 1 ? '' : 's'} imported${r.assigned ? `, ${r.assigned} handed over` : ''}.`);
        close();
        onLoaded();
      }
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={close} title="Import assets" size="xl" centered>
      <Stack>
        <Text size="sm" c="dimmed">
          One asset a row: asset tag and name, and optionally type, serial number, condition, purchase date, cost, employee code and
          assigned on. A row with an employee code hands the asset to that person.
        </Text>
        <Group gap="xs" justify="space-between">
          <Group gap="xs">
            <FileButton
              accept=".csv,text/csv"
              onChange={(f) => {
                if (!f) return;
                f.text().then((t) => {
                  setCsv(t);
                  setCheck(null);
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
          <SegmentedControl
            aria-label="Dates in the file"
            value={dates}
            onChange={(v) => {
              setDates(v);
              setCheck(null);
            }}
            data={[
              { value: 'bs', label: 'BS dates' },
              { value: 'ad', label: 'AD dates' },
            ]}
          />
        </Group>
        <Textarea
          label="CSV"
          autosize
          minRows={4}
          maxRows={12}
          value={csv}
          onChange={(e) => {
            setCsv(e.currentTarget.value);
            setCheck(null);
          }}
          styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)', fontSize: 12 } }}
        />
        {check ? (
          <Stack gap="xs">
            <Text size="sm">
              {check.total} row{check.total === 1 ? '' : 's'}: {check.ok} ready
              {check.assigned ? ` (${check.assigned} to hand over)` : ''}, {check.issues.length} with issues.
            </Text>
            {check.issues.length ? (
              <Alert color="yellow" variant="light" title="These rows will be skipped">
                <List size="sm">
                  {check.issues.map((x) => (
                    <List.Item key={x.row}>
                      Row {x.row}
                      {x.tag ? ` (${x.tag})` : ''}: {x.message}
                    </List.Item>
                  ))}
                </List>
              </Alert>
            ) : null}
          </Stack>
        ) : null}
        <Group justify="flex-end">
          <Button variant="default" onClick={close}>
            Cancel
          </Button>
          {check ? (
            <Button loading={busy} disabled={!check.ok} onClick={() => run(false)}>
              Import {check.ok} valid row{check.ok === 1 ? '' : 's'}
            </Button>
          ) : (
            <Button loading={busy} disabled={!csv.trim()} onClick={() => run(true)}>
              Check
            </Button>
          )}
        </Group>
      </Stack>
    </Modal>
  );
}
