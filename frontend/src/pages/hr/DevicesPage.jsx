import {
  ActionIcon,
  Alert,
  Anchor,
  Button,
  Code,
  Drawer,
  Group,
  Menu,
  Modal,
  NumberInput,
  Paper,
  Select,
  SimpleGrid,
  Stack,
  Tabs,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import {
  IconAlertTriangle,
  IconBan,
  IconCheck,
  IconClockPlus,
  IconDots,
  IconEraser,
  IconInfoCircle,
  IconKey,
  IconLink,
  IconMapPin,
  IconPlus,
  IconRefresh,
} from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { devices as devApi } from '../../api';
import { ApiError } from '../../api/client';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { Field } from '../../components/Kpi';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { StatusBadge, toneColor } from '../../components/StatusBadge';
import { fmtAd, fmtTime, relativeTime, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const ICON = { size: 16, stroke: 1.6 };

/** Active devices are shown as online/offline; pending and disabled keep their lifecycle status. */
function liveStatus(d) {
  if (d.status !== 'active') return d.status;
  return d.offline ? 'offline' : 'online';
}

const VENDOR = { zkteco: 'ZKTeco', hikvision: 'Hikvision', suprema: 'Suprema' };
const PROTOCOL = { adms: 'ADMS push', isapi: 'ISAPI' };
/** Terminals that can be added here, as the gateway speaks to them. */
const ADDABLE = [
  { value: 'zkteco', label: 'ZKTeco or eSSL (ADMS push)' },
  { value: 'hikvision', label: 'Hikvision (ISAPI events)' },
];
const SERIAL_RE = /^[A-Za-z0-9_.:-]{1,64}$/;
const REASON_MIN = 10;
const NEW_TERMINAL = { serialNo: '', vendor: 'zkteco', name: '', sourceCidr: '', hours: 72 };
const DAY_MS = 86_400_000;

/** A single address reads better without its /32 (or /128). */
function shortCidr(c) {
  return c && /\/(32|128)$/.test(c) ? c.replace(/\/(32|128)$/, '') : c;
}

function untilText(iso) {
  const h = Math.round((Date.parse(iso) - Date.now()) / 3_600_000);
  if (h < 1) return 'less than an hour';
  if (h < 48) return `${h} h`;
  return `${Math.round(h / 24)} days`;
}

/** Someone used this terminal's serial number from an address it is not bound to, in the last day. */
function recentlyRefused(d) {
  return !!d.source_refused_at && Date.now() - Date.parse(d.source_refused_at) < DAY_MS;
}

/** The address the terminal must push from (SEC-B-01): confirmed, learned at its first contact, or not known yet. */
function SourceCell({ d }) {
  return (
    <>
      {d.source_cidr ? (
        <Text size="sm" ff="monospace">
          {shortCidr(d.source_cidr)}
        </Text>
      ) : (
        <Text size="sm" c="dimmed">
          Not bound yet
        </Text>
      )}
      {d.source_cidr ? (
        <Text size="xs" c={d.source_confirmed ? 'dimmed' : 'orange'}>
          {d.source_confirmed ? 'Confirmed' : 'Learned, not confirmed'}
        </Text>
      ) : (
        <Text size="xs" c="dimmed">
          Taken from its first contact
        </Text>
      )}
      {recentlyRefused(d) ? (
        <Text size="xs" c="red">
          Refused {d.source_refused_ip} {relativeTime(d.source_refused_at)}
        </Text>
      ) : null}
    </>
  );
}

/** Pending terminals wait for their first contact only while the registration is open (SEC-B-06). */
function RegistrationNote({ d }) {
  if (d.status !== 'pending') return null;
  if (d.last_source_ip)
    return (
      <Text size="xs" c="orange">
        Made contact: check its address and activate it
      </Text>
    );
  if (d.registration_open)
    return (
      <Text size="xs" c="dimmed">
        Waits {untilText(d.pending_expires_at)} more for contact
      </Text>
    );
  return (
    <Text size="xs" c="orange">
      Registration expired
    </Text>
  );
}

/** What the address field of the activation dialog means for this terminal. */
function activateHint(d) {
  if (d?.source_cidr && d.last_source_ip)
    return 'Learned from its first contact; activating confirms it. Change it only if the terminal will push from elsewhere.';
  if (d?.source_cidr) return 'Given when the terminal was added; activating confirms it.';
  if (d?.registration_open)
    return 'The terminal has not contacted the gateway yet. Enter the address or network it pushes from, or wait for its first contact.';
  return 'The registration expired before the terminal made contact. Enter the address it pushes from, or renew the registration.';
}

export default function DevicesPage() {
  // The tab is in the URL (tab=unmapped), so the Overview's "Map the PINs" opens the unmapped punches directly.
  const [view, setView] = useUrlFilters({ tab: 'devices' });
  const q = useQuery(() => devApi.list(), []);
  const unmapped = useQuery(() => devApi.unmapped(), []);
  const [sel, setSel] = useState(null);
  const mappings = useQuery(() => devApi.mappings(sel.id), [sel?.id], { enabled: !!sel });
  const commands = useQuery(() => devApi.commands(sel.id), [sel?.id], { enabled: !!sel });
  const [map, setMap] = useState(null);
  const [mapEmp, setMapEmp] = useState(null);
  const [mapFrom, setMapFrom] = useState(todayNpt());
  const [busy, setBusy] = useState(false);
  const [activate, setActivate] = useState(null);
  const [actName, setActName] = useState('');
  const [actCidr, setActCidr] = useState('');
  const [disable, setDisable] = useState(null);
  const [issued, setIssued] = useState(null);
  const [add, setAdd] = useState(null);
  const [bind, setBind] = useState(null);
  const [bindCidr, setBindCidr] = useState('');
  const [clearLog, setClearLog] = useState(null);
  const [reason, setReason] = useState('');
  const requests = useQuery(() => devApi.commandRequests(sel.id), [sel?.id], { enabled: !!sel });
  // Punches the gateway held back (clock ahead, too old, locked day); reviewed on the Punch review page.
  const held = useQuery(() => devApi.quarantine({ status: 'pending' }), []);
  const issueKey = async (d) => {
    try {
      setIssued({ device: d, key: (await devApi.issueKey(d.id)).key });
    } catch (e) {
      toast.err(e);
    }
  };
  const physical = (q.data?.devices ?? []).filter((d) => !['mobile', 'kiosk', 'manual'].includes(d.vendor));
  const unmappedRows = unmapped.data?.punches ?? [];
  const refused = physical.filter(recentlyRefused);
  const heldCount = held.data?.counts?.pending ?? 0;

  const doAdd = async () => {
    if (!add) return;
    setBusy(true);
    try {
      const r = await devApi.register({
        serialNo: add.serialNo.trim(),
        vendor: add.vendor,
        ...(add.name.trim() ? { name: add.name.trim() } : {}),
        ...(add.sourceCidr.trim() ? { sourceCidr: add.sourceCidr.trim() } : {}),
        expiresInHours: Number(add.hours) || 72,
      });
      setAdd(null);
      toast.ok(`Terminal ${r.serial_no} added. Point it at the gateway within ${Number(add.hours) || 72} h, then activate it here.`);
      // A Hikvision terminal gets its key now, once.
      if (r.key) setIssued({ device: { serial_no: r.serial_no, name: add.name.trim() || null }, key: r.key });
      await q.reload();
    } catch (e) {
      toast.err(e, 'Terminal not added');
    } finally {
      setBusy(false);
    }
  };
  const renew = async (d) => {
    try {
      await devApi.register({ serialNo: d.serial_no, vendor: d.vendor });
      toast.ok(`Registration of ${d.serial_no} renewed for 72 h.`);
      await q.reload();
    } catch (e) {
      toast.err(e, 'Registration not renewed');
    }
  };
  const openBind = (d) => {
    setBind(d);
    setBindCidr(shortCidr(d.source_cidr) ?? '');
  };
  const saveBind = async (cidr) => {
    if (!bind) return;
    setBusy(true);
    try {
      await devApi.setSource(bind.id, cidr);
      toast.ok(cidr ? 'Address saved. Pushes from anywhere else are refused.' : 'Binding cleared. The next contact is learned again.');
      setBind(null);
      setSel(null);
      await q.reload();
    } catch (e) {
      toast.err(e, 'Address not saved');
    } finally {
      setBusy(false);
    }
  };
  const askClearLog = async () => {
    if (!clearLog || reason.trim().length < REASON_MIN) return;
    setBusy(true);
    try {
      await devApi.requestCommand(clearLog.id, 'CLEAR LOG', reason.trim());
      toast.ok('Sent for approval. Another HR person or an administrator must approve it in Approvals.');
      setClearLog(null);
      setReason('');
      await requests.reload();
    } catch (e) {
      toast.err(e, 'Request not sent');
    } finally {
      setBusy(false);
    }
  };

  const doMap = async () => {
    if (!map || !mapEmp || !mapFrom) return;
    setBusy(true);
    try {
      const r = await devApi.map(map.deviceId, {
        pin: map.pin,
        employeeId: mapEmp,
        from: mapFrom,
        ...(map.replace ? { replace: true } : {}),
      });
      toast.ok(`PIN ${map.pin} mapped. ${r.reattributed} earlier day(s) re-attributed and recalculated.`);
      setMap(null);
      await Promise.all([unmapped.reload(), mappings.reload(), q.reload()]);
    } catch (e) {
      // The PIN already belongs to someone else from that date: ask before moving it (and their punches) across.
      if (e instanceof ApiError && e.status === 409 && !map.replace) setMap({ ...map, replace: true, conflict: e.message });
      else toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const syncUsers = async (d) => {
    try {
      const r = await devApi.syncUsers(d.id);
      toast.ok(`${r.queued} user records queued for the terminal.`);
      if (sel?.id === d.id) await commands.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const openActivate = (d) => {
    setActivate(d);
    setActName(d.name ?? '');
    setActCidr(shortCidr(d.source_cidr) ?? '');
  };
  // Activating confirms the learned address; a changed or newly typed one is sent with the activation.
  const actCidrChanged = actCidr.trim() !== '' && actCidr.trim() !== (shortCidr(activate?.source_cidr) ?? '');

  return (
    <Stack gap="lg">
      <PageHeader
        title="Devices"
        subtitle="Biometric terminals connected to the gateway. Add a terminal here before pointing it at the gateway; it sends punches only from its own address, and only after you activate it."
        actions={
          <Button leftSection={<IconPlus {...ICON} />} onClick={() => setAdd({ ...NEW_TERMINAL })}>
            Add terminal
          </Button>
        }
      />
      {refused.length ? (
        <Alert variant="light" color="red" icon={<IconAlertTriangle {...ICON} />} title="Contact refused from an unexpected address">
          {refused.map((d) => `${d.name ?? d.serial_no} from ${d.source_refused_ip} (${relativeTime(d.source_refused_at)})`).join('; ')}. If
          the terminal moved, set its new address; otherwise someone may be using its serial number to send punches.
        </Alert>
      ) : null}
      {heldCount ? (
        <Alert variant="light" color="orange" icon={<IconInfoCircle {...ICON} />}>
          {heldCount === 1 ? '1 punch is' : `${heldCount} punches are`} held back for review: a terminal clock ahead of the server, older
          than the backlog window, or on a day payroll has locked.{' '}
          <Anchor component={Link} to="/attendance/quarantine" size="sm">
            Review held punches
          </Anchor>
        </Alert>
      ) : null}
      <Tabs value={view.tab === 'unmapped' ? 'unmapped' : 'devices'} onChange={(v) => setView({ tab: v ?? 'devices' })}>
        <Tabs.List>
          <Tabs.Tab value="devices">
            Terminals{' '}
            <Text span c="dimmed" size="sm" className="num">
              {physical.length}
            </Text>
          </Tabs.Tab>
          <Tabs.Tab value="unmapped">
            Unmapped punches{' '}
            <Text span c="dimmed" size="sm" className="num">
              {unmappedRows.length}
            </Text>
          </Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="devices" pt="md">
          <DataTable
            rows={physical}
            rowKey={(d) => d.id}
            loading={q.loading}
            error={q.error}
            emptyTitle="No terminals yet"
            emptyHint="Add a terminal with its serial number, then point it at the gateway (see docs/gateway.md). The gateway refuses terminals nobody added."
            onRowClick={setSel}
            columns={[
              {
                key: 'name',
                header: 'Device',
                render: (d) => (
                  <Group gap={10} wrap="nowrap">
                    <span className="hj-dot" style={{ background: toneColor(liveStatus(d)) }} aria-hidden />
                    <div style={{ minWidth: 0 }}>
                      <Text size="sm" fw={500} style={{ overflowWrap: 'anywhere' }}>
                        {d.name ?? 'Unnamed terminal'}
                      </Text>
                      <Text size="xs" c="dimmed" ff="monospace">
                        {d.serial_no}
                      </Text>
                    </div>
                  </Group>
                ),
              },
              {
                key: 'vendor',
                header: 'Vendor',
                render: (d) => (
                  <>
                    <Text size="sm">{VENDOR[d.vendor] ?? d.vendor}</Text>
                    <Text size="xs" c="dimmed">
                      {PROTOCOL[d.protocol] ?? d.protocol}
                    </Text>
                  </>
                ),
              },
              {
                key: 'status',
                header: 'Status',
                render: (d) => (
                  <>
                    <StatusBadge status={liveStatus(d)} />
                    <RegistrationNote d={d} />
                  </>
                ),
              },
              { key: 'source', header: 'Address', render: (d) => <SourceCell d={d} /> },
              {
                key: 'seen',
                header: 'Last seen',
                render: (d) => (
                  <Text size="sm" c={d.last_seen_at ? 'inherit' : 'dimmed'}>
                    {d.last_seen_at ? relativeTime(d.last_seen_at) : 'Never'}
                  </Text>
                ),
              },
              { key: 'users', header: 'Mapped PINs', render: (d) => <span className="num">{d.mapped_users}</span>, align: 'right' },
              {
                key: 'fw',
                header: 'Firmware',
                render: (d) => (
                  <Text size="sm" c="dimmed">
                    {d.fw_version ?? d.push_version ?? '—'}
                  </Text>
                ),
              },
              {
                key: 'a',
                header: '',
                align: 'right',
                width: 90,
                render: (d) => (
                  <Group gap={4} justify="flex-end" wrap="nowrap" onClick={(e) => e.stopPropagation()}>
                    {d.status === 'pending' ? (
                      <Button size="xs" leftSection={<IconCheck {...ICON} />} onClick={() => openActivate(d)}>
                        Activate
                      </Button>
                    ) : null}
                    <Menu position="bottom-end" withinPortal>
                      <Menu.Target>
                        <ActionIcon variant="subtle" color="gray" aria-label="Device actions">
                          <IconDots {...ICON} />
                        </ActionIcon>
                      </Menu.Target>
                      <Menu.Dropdown>
                        <Menu.Item leftSection={<IconInfoCircle {...ICON} />} onClick={() => setSel(d)}>
                          View details
                        </Menu.Item>
                        {d.status === 'pending' ? (
                          <Menu.Item leftSection={<IconCheck {...ICON} />} onClick={() => openActivate(d)}>
                            Activate
                          </Menu.Item>
                        ) : null}
                        {d.status === 'pending' && !d.registration_open && d.company_id && ADDABLE.some((v) => v.value === d.vendor) ? (
                          <Menu.Item leftSection={<IconClockPlus {...ICON} />} onClick={() => void renew(d)}>
                            Renew registration
                          </Menu.Item>
                        ) : null}
                        <Menu.Item leftSection={<IconMapPin {...ICON} />} onClick={() => openBind(d)}>
                          {d.source_cidr && !d.source_confirmed ? 'Confirm or change address' : 'Set address'}
                        </Menu.Item>
                        <Menu.Item leftSection={<IconLink {...ICON} />} onClick={() => setMap({ deviceId: d.id, pin: '' })}>
                          Map a PIN
                        </Menu.Item>
                        <Menu.Item leftSection={<IconRefresh {...ICON} />} onClick={() => void syncUsers(d)}>
                          Sync users to device
                        </Menu.Item>
                        {d.protocol !== 'adms' && d.company_id ? (
                          <Menu.Item leftSection={<IconKey {...ICON} />} onClick={() => void issueKey(d)}>
                            Issue new device key
                          </Menu.Item>
                        ) : null}
                        {d.status === 'active' ? (
                          <>
                            <Menu.Divider />
                            <Menu.Item color="red" leftSection={<IconBan {...ICON} />} onClick={() => setDisable(d)}>
                              Disable device
                            </Menu.Item>
                          </>
                        ) : null}
                      </Menu.Dropdown>
                    </Menu>
                  </Group>
                ),
              },
            ]}
          />
        </Tabs.Panel>

        <Tabs.Panel value="unmapped" pt="md">
          <Text size="sm" c="dimmed" mb="sm">
            Punches from device PINs that are not linked to an employee. Map the PIN and earlier punches are re-attributed automatically.
          </Text>
          <DataTable
            rows={unmappedRows}
            rowKey={(p) => p.id}
            loading={unmapped.loading}
            error={unmapped.error}
            emptyTitle="Every punch is attributed"
            emptyHint="Punches from PINs that are not mapped to an employee will appear here."
            columns={[
              {
                key: 'pin',
                header: 'PIN',
                render: (p) => (
                  <Text size="sm" fw={500} ff="monospace">
                    {p.device_user_pin}
                  </Text>
                ),
              },
              {
                key: 'sn',
                header: 'Device',
                render: (p) => (
                  <Text size="sm" ff="monospace" c="dimmed">
                    {p.device_sn}
                  </Text>
                ),
              },
              {
                key: 'when',
                header: 'Last punch',
                render: (p) => (
                  <>
                    <Text size="sm">{fmtAd(p.local_date)}</Text>
                    <Text size="xs" c="dimmed" className="num">
                      {fmtTime(p.punched_at)}
                    </Text>
                  </>
                ),
              },
              { key: 'n', header: 'Punches for PIN', render: (p) => <span className="num">{p.total_for_pin}</span>, align: 'right' },
              {
                key: 'a',
                header: '',
                align: 'right',
                render: (p) => (
                  <Button
                    size="xs"
                    variant="default"
                    leftSection={<IconLink {...ICON} />}
                    onClick={() => {
                      setMap({ deviceId: p.device_id, pin: p.device_user_pin });
                      setMapFrom(p.local_date);
                    }}
                  >
                    Map PIN
                  </Button>
                ),
              },
            ]}
          />
        </Tabs.Panel>
      </Tabs>

      <Drawer
        opened={!!sel}
        onClose={() => setSel(null)}
        position="right"
        size="lg"
        title={<Text fw={600}>{sel?.name ?? sel?.serial_no ?? ''}</Text>}
      >
        {sel ? (
          <Stack gap="lg">
            <SimpleGrid cols={2} spacing="md">
              <Field label="Status">
                <StatusBadge status={liveStatus(sel)} />
              </Field>
              <Field label="Last seen">{sel.last_seen_at ? relativeTime(sel.last_seen_at) : 'Never'}</Field>
              <Field label="Serial number">{sel.serial_no}</Field>
              <Field label="Vendor">
                {VENDOR[sel.vendor] ?? sel.vendor} ({PROTOCOL[sel.protocol] ?? sel.protocol})
              </Field>
              <Field label="Firmware">{sel.fw_version ?? sel.push_version ?? '—'}</Field>
              <Field label="Mapped PINs">{sel.mapped_users}</Field>
              <Field label="Address">
                <SourceCell d={sel} />
              </Field>
              {sel.status === 'pending' ? (
                <Field label="Registration">{sel.registration_open ? `Open for ${untilText(sel.pending_expires_at)}` : 'Closed'}</Field>
              ) : (
                <Field label="Device key">{sel.protocol === 'isapi' ? (sel.has_key ? 'Issued' : 'None') : 'Not used (ADMS)'}</Field>
              )}
            </SimpleGrid>
            <Group gap="xs" wrap="wrap">
              <Button size="xs" leftSection={<IconLink {...ICON} />} onClick={() => setMap({ deviceId: sel.id, pin: '' })}>
                Map a PIN
              </Button>
              <Button size="xs" variant="default" leftSection={<IconRefresh {...ICON} />} onClick={() => void syncUsers(sel)}>
                Sync users
              </Button>
              <Button size="xs" variant="default" leftSection={<IconMapPin {...ICON} />} onClick={() => openBind(sel)}>
                Address
              </Button>
              <Select
                size="xs"
                w={190}
                placeholder="Send a command"
                value={null}
                data={['CHECK', 'INFO', 'LOG', 'REBOOT', 'DATA QUERY USERINFO']}
                onChange={async (v) => {
                  if (!v) return;
                  try {
                    await devApi.command(sel.id, v);
                    toast.ok(`${v} queued.`);
                    await commands.reload();
                  } catch (e) {
                    toast.err(e);
                  }
                }}
              />
            </Group>
            <div>
              <SectionTitle hint="Which device PIN belongs to which employee.">PIN mappings</SectionTitle>
              <DataTable
                rows={mappings.data?.mappings ?? []}
                rowKey={(m) => `${m.device_user_pin}-${m.valid}`}
                loading={mappings.loading}
                error={mappings.error}
                emptyTitle="No PIN mappings yet"
                emptyHint="Map a PIN to link punches from this terminal to an employee."
                maxHeight={260}
                columns={[
                  {
                    key: 'pin',
                    header: 'PIN',
                    render: (m) => (
                      <Text size="sm" ff="monospace">
                        {m.device_user_pin}
                      </Text>
                    ),
                  },
                  {
                    key: 'emp',
                    header: 'Employee',
                    render: (m) => (
                      <>
                        <Text size="sm" fw={500}>
                          {m.name_en}
                        </Text>
                        <Text size="xs" c="dimmed">
                          {m.emp_code}
                        </Text>
                      </>
                    ),
                  },
                  {
                    key: 'valid',
                    header: 'Valid',
                    render: (m) => (
                      <Text size="sm" c="dimmed">
                        {m.valid}
                      </Text>
                    ),
                  },
                ]}
              />
            </div>
            {sel.status === 'active' ? (
              <div>
                <SectionTitle
                  hint="Deletes every punch stored on the terminal. Another HR person or an administrator approves it before it is sent."
                  actions={
                    <Button size="xs" variant="light" color="red" leftSection={<IconEraser {...ICON} />} onClick={() => setClearLog(sel)}>
                      Clear the terminal log
                    </Button>
                  }
                >
                  Clear log requests
                </SectionTitle>
                {(requests.data?.requests ?? []).slice(0, 5).map((r) => (
                  <Paper key={r.id} withBorder p="xs" mb={6}>
                    <Group justify="space-between" wrap="nowrap" gap="sm">
                      <Text size="sm">
                        {r.command}, asked by {r.requested_by_name ?? 'someone'} {relativeTime(r.created_at)}
                      </Text>
                      <StatusBadge status={r.status} />
                    </Group>
                    <Text size="xs" c="dimmed">
                      “{r.reason}”
                    </Text>
                    {r.decided_by_name ? (
                      <Text size="xs" c="dimmed">
                        {r.status === 'approved' ? 'Approved' : 'Decided'} by {r.decided_by_name}
                        {r.decision_reason ? `: “${r.decision_reason}”` : ''}
                      </Text>
                    ) : null}
                  </Paper>
                ))}
                {!requests.loading && !requests.data?.requests?.length ? (
                  <Text size="sm" c="dimmed">
                    No requests.
                  </Text>
                ) : null}
              </div>
            ) : null}
            <div>
              <SectionTitle>Recent commands</SectionTitle>
              <Paper withBorder p="sm" mah={200} style={{ overflow: 'auto' }}>
                {(commands.data?.commands ?? []).slice(0, 10).map((c) => (
                  <Group key={c.id} justify="space-between" wrap="nowrap" gap="sm" py={3}>
                    <Text size="xs" ff="monospace" truncate>
                      #{c.id} {c.command.slice(0, 50)}
                    </Text>
                    <Text size="xs" c="dimmed" style={{ whiteSpace: 'nowrap' }}>
                      {c.status}
                      {c.return_code !== null ? ` (${c.return_code})` : ''}
                    </Text>
                  </Group>
                ))}
                {!commands.data?.commands.length ? (
                  <Text size="sm" c="dimmed">
                    No commands sent yet.
                  </Text>
                ) : null}
              </Paper>
            </div>
          </Stack>
        ) : null}
      </Drawer>

      <Modal opened={!!map} onClose={() => setMap(null)} title="Map a device PIN" centered>
        <Stack>
          <TextInput
            label="Device PIN"
            description="The user ID enrolled on the terminal."
            value={map?.pin ?? ''}
            onChange={(e) => map && setMap({ deviceId: map.deviceId, pin: e.currentTarget.value })}
            required
          />
          <EmployeePicker value={mapEmp} onChange={setMapEmp} required />
          <DateField
            label="Valid from"
            value={mapFrom}
            onChange={setMapFrom}
            required
            description="Unmapped punches from this date on are re-attributed to the employee."
          />
          {map?.replace ? (
            <Alert variant="light" color="orange" title="This PIN is already in use">
              {map.conflict} Replacing it moves that person's punches from the chosen date to the employee above and recalculates both.
            </Alert>
          ) : null}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setMap(null)}>
              Cancel
            </Button>
            <Button loading={busy} color={map?.replace ? 'orange' : 'brand'} disabled={!map?.pin || !mapEmp || !mapFrom} onClick={doMap}>
              {map?.replace ? 'Replace mapping' : 'Map PIN'}
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal
        opened={!!issued}
        onClose={() => setIssued(null)}
        title={`Device key for ${issued?.device.name ?? issued?.device.serial_no ?? ''}`}
        centered
      >
        <Stack>
          <Text size="sm" c="dimmed">
            Enter this key in the terminal's listening-host settings as <Code>?key=…</Code> (or send it as the <Code>X-Device-Key</Code>{' '}
            header). It is shown only once; issuing a new key stops the old one working.
          </Text>
          <Code block>{issued?.key}</Code>
          <Alert variant="light" color="yellow">
            Copy it now. Hajiri stores only a fingerprint of the key.
          </Alert>
          <Group justify="flex-end">
            <Button
              variant="default"
              onClick={() => void navigator.clipboard?.writeText(issued?.key ?? '').then(() => toast.ok('Key copied.'))}
            >
              Copy key
            </Button>
            <Button onClick={() => setIssued(null)}>Done</Button>
          </Group>
        </Stack>
      </Modal>
      <Modal opened={!!activate} onClose={() => setActivate(null)} title={`Activate ${activate?.serial_no ?? ''}`} centered>
        <Stack>
          <Text size="sm" c="dimmed">
            Only activate terminals you installed. Once active, this device can submit punches for your company, from its address only.
          </Text>
          <TextInput
            label="Name"
            description="Where the terminal is, so people recognise it."
            value={actName}
            onChange={(e) => setActName(e.currentTarget.value)}
            placeholder="Front door"
          />
          <TextInput
            label="Address"
            ff="monospace"
            description={activateHint(activate)}
            value={actCidr}
            onChange={(e) => setActCidr(e.currentTarget.value)}
            placeholder="192.168.1.50 or 192.168.1.0/24"
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setActivate(null)}>
              Cancel
            </Button>
            <Button
              leftSection={<IconCheck {...ICON} />}
              onClick={async () => {
                if (!activate) return;
                try {
                  await devApi.activate(activate.id, {
                    ...(actName ? { name: actName } : {}),
                    ...(actCidrChanged ? { sourceCidr: actCidr.trim() } : {}),
                  });
                  toast.ok('Device activated.');
                  setActivate(null);
                  await q.reload();
                } catch (e) {
                  toast.err(e);
                }
              }}
            >
              Activate device
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={!!add} onClose={() => setAdd(null)} title="Add a terminal" centered>
        {add ? (
          <Stack>
            <Text size="sm" c="dimmed">
              The gateway answers only terminals added here. Add it, point it at the gateway, then activate it once it has made contact.
            </Text>
            <TextInput
              label="Serial number"
              description="From the terminal's system information menu, exactly as shown."
              ff="monospace"
              required
              value={add.serialNo}
              error={add.serialNo && !SERIAL_RE.test(add.serialNo.trim()) ? 'Letters, digits, dots, dashes, underscores or colons' : null}
              onChange={(e) => setAdd({ ...add, serialNo: e.currentTarget.value })}
            />
            <Select
              label="Type"
              data={ADDABLE}
              value={add.vendor}
              allowDeselect={false}
              onChange={(v) => setAdd({ ...add, vendor: v ?? 'zkteco' })}
            />
            <TextInput
              label="Name"
              placeholder="Front door"
              value={add.name}
              onChange={(e) => setAdd({ ...add, name: e.currentTarget.value })}
            />
            <TextInput
              label="Address"
              ff="monospace"
              description="The address or network the terminal pushes from. Leave empty to take it from its first contact and confirm it when you activate."
              placeholder="192.168.1.50"
              value={add.sourceCidr}
              onChange={(e) => setAdd({ ...add, sourceCidr: e.currentTarget.value })}
            />
            <NumberInput
              label="Wait for first contact (hours)"
              description="After this the gateway refuses it again until you renew the registration."
              min={1}
              max={720}
              value={add.hours}
              onChange={(v) => setAdd({ ...add, hours: v })}
            />
            {add.vendor === 'hikvision' ? (
              <Alert variant="light" color="blue">
                A Hikvision terminal gets a device key when you add it, shown once.
              </Alert>
            ) : null}
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setAdd(null)}>
                Cancel
              </Button>
              <Button loading={busy} disabled={!SERIAL_RE.test(add.serialNo.trim())} onClick={() => void doAdd()}>
                Add terminal
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>

      <Modal opened={!!bind} onClose={() => setBind(null)} title={`Address of ${bind?.name ?? bind?.serial_no ?? ''}`} centered>
        <Stack>
          <Text size="sm" c="dimmed">
            The gateway accepts this terminal only from this address or network, and refuses and reports every other. Use the narrowest
            network that covers it (a /16 at the widest).
          </Text>
          {bind?.last_source_ip ? (
            <Text size="sm">
              Last contact came from <Code>{bind.last_source_ip}</Code>
              {bind.last_seen_at ? `, ${relativeTime(bind.last_seen_at)}` : ''}.
            </Text>
          ) : null}
          <TextInput
            label="Address or network"
            ff="monospace"
            value={bindCidr}
            onChange={(e) => setBindCidr(e.currentTarget.value)}
            placeholder="192.168.1.50 or 192.168.1.0/24"
          />
          <Group justify="space-between">
            <Button variant="subtle" color="gray" disabled={!bind?.source_cidr} loading={busy} onClick={() => void saveBind(null)}>
              Clear binding
            </Button>
            <Group gap="xs">
              <Button variant="default" onClick={() => setBind(null)}>
                Cancel
              </Button>
              <Button
                leftSection={<IconCheck {...ICON} />}
                loading={busy}
                disabled={!bindCidr.trim()}
                onClick={() => void saveBind(bindCidr.trim())}
              >
                {bind?.source_cidr && !bind.source_confirmed && bindCidr.trim() === shortCidr(bind.source_cidr)
                  ? 'Confirm address'
                  : 'Save address'}
              </Button>
            </Group>
          </Group>
        </Stack>
      </Modal>

      <Modal
        opened={!!clearLog}
        onClose={() => setClearLog(null)}
        title={`Clear the log of ${clearLog?.name ?? clearLog?.serial_no ?? ''}`}
        centered
      >
        <Stack>
          <Alert variant="light" color="red" icon={<IconAlertTriangle {...ICON} />}>
            This deletes every punch stored on the terminal. Ask for it only once all of them have reached Hajiri; another HR person or an
            administrator must approve it in Approvals before it is sent.
          </Alert>
          <Textarea
            label="Reason"
            required
            autosize
            minRows={2}
            maxLength={500}
            value={reason}
            onChange={(e) => setReason(e.currentTarget.value)}
            description={`At least ${REASON_MIN} characters, for the approver and the audit log.`}
            placeholder="Memory almost full; every punch up to today is in Hajiri"
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setClearLog(null)}>
              Cancel
            </Button>
            <Button color="red" loading={busy} disabled={reason.trim().length < REASON_MIN} onClick={() => void askClearLog()}>
              Ask for approval
            </Button>
          </Group>
        </Stack>
      </Modal>

      <ConfirmDialog
        opened={!!disable}
        onClose={() => setDisable(null)}
        title={`Disable ${disable?.name ?? disable?.serial_no ?? 'device'}?`}
        confirmLabel="Disable device"
        message="Punches from this terminal will be rejected until it is activated again. Existing attendance is kept."
        onConfirm={async () => {
          if (!disable) return;
          try {
            await devApi.disable(disable.id);
            toast.ok('Device disabled.');
            await q.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
    </Stack>
  );
}
