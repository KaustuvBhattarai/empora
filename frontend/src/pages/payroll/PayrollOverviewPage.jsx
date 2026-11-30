import { Anchor, Button, Group, Modal, Paper, SimpleGrid, Stack, Text } from '@mantine/core';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { payroll as payApi } from '../../api';
import { pay } from '../../api/pay';
import { DataTable } from '../../components/DataTable';
import { EmptyState } from '../../components/EmptyState';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { fmtAd } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const RUN_TYPE = { off_cycle: 'Off-cycle', supplementary: 'Supplementary', bonus: 'Bonus', arrears: 'Arrears' };

/** A count that opens the page with exactly those rows ("–" for none). */
function Count({ n, to, onClick }) {
  if (!n) return <Text c="dimmed">–</Text>;
  if (onClick)
    return (
      <Anchor component="button" type="button" fw={600} onClick={onClick}>
        {n}
      </Anchor>
    );
  return (
    <Anchor component={Link} to={to} fw={600}>
      {n}
    </Anchor>
  );
}

function Row({ label, children }) {
  return (
    <Group justify="space-between" wrap="nowrap" gap="sm">
      <Text size="sm">{label}</Text>
      {children}
    </Group>
  );
}

function Card({ title, children }) {
  return (
    <Paper withBorder p="md" radius="md">
      <Stack gap="xs">
        <Text fw={600}>{title}</Text>
        {children}
      </Stack>
    </Paper>
  );
}

/**
 * Payroll overview, as Rigo's Payroll Management dashboard: the current period and its run, add-on pay, the attendance
 * check, the changes of the period, alerts, the employees' pending requests and the HR actions waiting. Every count opens
 * the page that lists exactly those rows.
 */
export default function PayrollOverviewPage() {
  const q = useQuery(() => pay.overview(), []);
  const navigate = useNavigate();
  const [people, setPeople] = useState(null);
  const [busy, setBusy] = useState(false);
  const d = q.data;
  if (q.error) return <EmptyState title="Overview not available" hint={String(q.error)} />;
  if (!d) return null;
  const c = d.current;
  const startNext = async () => {
    setBusy(true);
    try {
      const p = await payApi.createPeriod(c.next.bsYear, c.next.bsMonth);
      const r = await payApi.createRun({ periodId: p.period.id, runType: 'regular' });
      navigate(`/payroll/runs/${r.id}`);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const a = d.attendance;
  return (
    <Stack gap="lg">
      <PageHeader title="Payroll overview" subtitle="This period at a glance: the run, what changed, what is waiting." />
      <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
        <Card title="Current period">
          <Group justify="space-between">
            <Text size="lg" fw={600}>
              {c.label}
            </Text>
            {c.run ? <StatusBadge status={c.run.status} /> : <Text c="dimmed">Not started</Text>}
          </Group>
          <Text size="sm" c="dimmed">
            {fmtAd(c.from)} to {fmtAd(c.to)}
            {c.run?.headcount ? ` · ${c.run.headcount} employees` : ''}
          </Text>
          <Group gap="xs">
            {c.run ? (
              <>
                <Button component={Link} to={`/payroll/runs/${c.run.id}`} size="sm">
                  Open pay run
                </Button>
                <Button component={Link} to={`/payroll/runs/${c.run.id}/arrears`} size="sm" variant="default">
                  Arrear review
                </Button>
              </>
            ) : (
              <Button component={Link} to="/payroll" size="sm">
                Start pay run
              </Button>
            )}
            {c.canStartNext ? (
              <Button variant="default" size="sm" loading={busy} onClick={() => void startNext()}>
                Start {c.next.label}
              </Button>
            ) : null}
          </Group>
        </Card>
        <Card title="Add-on pay">
          {d.addOn.runs.length ? (
            d.addOn.runs.map((r) => (
              <Row key={r.id} label={RUN_TYPE[r.runType] ?? r.runType}>
                <Anchor component={Link} to={`/payroll/runs/${r.id}`} size="sm">
                  <StatusBadge status={r.status} />
                </Anchor>
              </Row>
            ))
          ) : (
            <Text size="sm" c="dimmed">
              No add-on runs this period.
            </Text>
          )}
          <Anchor component={Link} to="/payroll" size="sm">
            New add-on run
          </Anchor>
        </Card>
        <Card title="Attendance check">
          <Row label="People with issues">
            <Count n={a.employees} to={a.link} />
          </Row>
          <Row label="Missing punches">
            <Count n={a.missing} to={`${a.link}&show=missing`} />
          </Row>
          <Row label="Unexplained absences">
            <Count n={a.absent} to={`${a.link}&show=absent`} />
          </Row>
          <Row label="Requests waiting">
            <Count n={a.pendingLeave + a.pendingTime} to={`${a.link}&show=pending`} />
          </Row>
        </Card>
        <Card title="Changes this period">
          <Row label="Pay changes">
            <Count n={d.changes.payChanges.count} to={d.changes.payChanges.link} />
          </Row>
          <Row label="New joins">
            <Count n={d.changes.joiners.length} onClick={() => setPeople({ title: 'New joins', rows: d.changes.joiners })} />
          </Row>
          <Row label="Leaving">
            <Count n={d.changes.leavers.length} onClick={() => setPeople({ title: 'Leaving', rows: d.changes.leavers })} />
          </Row>
        </Card>
        <Card title="Alerts">
          <Row label="Stop payment">
            <Count n={d.alerts.stopped.count} to={d.alerts.stopped.link} />
          </Row>
          <Row label="Held pay">
            <Count n={d.alerts.held.count} to={d.alerts.held.link} />
          </Row>
          <Row label="Contracts ending in 30 days">
            <Count n={d.alerts.contractsEnding.count} to={d.alerts.contractsEnding.link} />
          </Row>
        </Card>
        <Card title="Pending requests">
          {d.employeeRequests.map((r) => (
            <Row key={r.type} label={r.label}>
              <Count n={r.count} to={r.link} />
            </Row>
          ))}
        </Card>
        <Card title="HR actions waiting">
          {d.hrActions.map((r) => (
            <Row key={r.key} label={r.label}>
              <Count n={r.count} to={r.link} />
            </Row>
          ))}
        </Card>
      </SimpleGrid>
      <Modal opened={!!people} onClose={() => setPeople(null)} title={people?.title} centered>
        <DataTable
          rows={people?.rows ?? []}
          rowKey={(r) => r.employeeId}
          columns={[
            {
              key: 'emp',
              header: 'Employee',
              render: (r) => (
                <Anchor component={Link} to={`/employees/${r.employeeId}`} size="sm">
                  {r.name} ({r.empCode})
                </Anchor>
              ),
            },
            { key: 'date', header: 'Date', render: (r) => fmtAd(r.date) },
          ]}
        />
      </Modal>
    </Stack>
  );
}
