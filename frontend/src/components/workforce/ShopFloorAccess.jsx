import { Alert, Button, Group, Modal, Paper, Select, SimpleGrid, Stack, Text, TextInput } from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { useState } from 'react';
import { settings as settingsApi } from '../../api';
import { workforce } from '../../api/workforce';
import { useAuth } from '../../auth/AuthProvider';
import { fmtAd } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { DateField } from '../BsDatePicker';
import { ConfirmDialog } from '../ConfirmDialog';
import { DataTable } from '../DataTable';
import { SectionTitle } from '../PageHeader';
import { QrCode } from '../QrCode';

const today = () => new Date(Date.now() + 345 * 60_000).toISOString().slice(0, 10);
const day = (iso) => (iso ? fmtAd(String(iso).slice(0, 10)) : '');

/** A PIN or badge code, shown once to the person who issued it. */
function Secret({ secret, onClose }) {
  return (
    <Modal opened={!!secret} onClose={onClose} title={secret?.title} centered>
      {secret ? (
        <Stack gap="md" align="center">
          {secret.qr ? <QrCode value={secret.value} size={180} label={`Badge for ${secret.who}`} /> : null}
          <Text ff="monospace" fz={secret.qr ? 18 : 32} fw={700} style={{ letterSpacing: '0.12em' }} ta="center">
            {secret.value}
          </Text>
          <Text size="sm" c="dimmed" ta="center">
            For {secret.who}. {secret.hint} It is not shown again: Hajiri keeps only{' '}
            {secret.qr ? 'the badge number and a hash of the rest' : 'a hash of it'}.
          </Text>
          <Button onClick={onClose}>Done</Button>
        </Stack>
      ) : null}
    </Modal>
  );
}

function DevicePinDrawer({ opened, onClose, onSave, ending }) {
  const branches = useQuery(() => (opened ? settingsApi.branches() : Promise.resolve({ branches: [] })), [opened]);
  const [f, setF] = useState({ branchId: null, pin: '', from: today() });
  const [busy, setBusy] = useState(false);
  const list = branches.data?.branches ?? [];
  const save = async () => {
    setBusy(true);
    try {
      await onSave(ending ? { branchId: ending.branchId, from: f.from } : f);
      setF({ branchId: null, pin: '', from: today() });
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened={opened} onClose={onClose} position="right" size="md" title={ending ? 'End the branch device PIN' : 'Branch device PIN'}>
      <Stack gap="md">
        <Text size="sm" c="dimmed">
          {ending
            ? `Stops terminal user ${ending.pin} at ${ending.branchName} from the date you choose.`
            : 'The terminal user number holds on every terminal of the branch; a mapping made on one terminal still wins there. It applies from today on: earlier punches are not moved to this person.'}
        </Text>
        {ending ? null : (
          <>
            <Select
              label="Branch"
              required
              data={list.map((b) => ({ value: b.id, label: `${b.code} · ${b.name_en}` }))}
              value={f.branchId}
              onChange={(v) => setF((x) => ({ ...x, branchId: v }))}
            />
            <TextInput
              label="Terminal user number"
              required
              maxLength={24}
              value={f.pin}
              onChange={(e) => {
                const pin = e.currentTarget.value.trim();
                setF((x) => ({ ...x, pin }));
              }}
            />
          </>
        )}
        <DateField label="From" required value={f.from} onChange={(v) => setF((x) => ({ ...x, from: v }))} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={save} loading={busy} disabled={!f.from || (!ending && (!f.branchId || !f.pin))}>
            Save
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}

/**
 * Shop-floor access of one person (docs/industrial-baseline.md §5): a kiosk PIN or a printed badge for the kiosk
 * tablet, a sign-in PIN for signing in with the employee code, and branch-wide terminal user numbers. PINs and badge
 * codes are made by the server and shown once here.
 */
export function ShopFloorAccess({ employeeId }) {
  const { hasRole } = useAuth();
  const q = useQuery(() => workforce.shopFloor(employeeId), [employeeId]);
  const [secret, setSecret] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const [pinDrawer, setPinDrawer] = useState(null);
  const s = q.data;
  const run = async (fn, show) => {
    try {
      const r = await fn();
      if (show) setSecret(show(r));
      else toast.ok('Done.');
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const ask = (title, message, confirmLabel, action) => setConfirm({ title, message, confirmLabel, action });
  const who = (r) => (r.employee ? `${r.employee.name} (${r.employee.empCode})` : 'this person');

  if (q.error)
    return (
      <Alert color="gray" variant="light" title="Shop-floor access">
        {String(q.error.message ?? q.error)}
      </Alert>
    );
  const pinState = s?.signInPin?.retiredAt
    ? `Turned off on ${day(s.signInPin.retiredAt)} after wrong attempts`
    : s?.signInPin
      ? `Issued on ${day(s.signInPin.issuedAt)}`
      : 'None';
  return (
    <Stack gap="md">
      <SectionTitle hint="For people without a phone or a work e-mail: punching at the kiosk and terminals, and signing in with the employee code.">
        Shop-floor access
      </SectionTitle>
      <SimpleGrid cols={{ base: 1, md: 3 }}>
        <Paper withBorder p="md">
          <Stack gap="xs">
            <Text fw={600}>Kiosk PIN</Text>
            <Text size="sm" c="dimmed">
              {s?.kioskPin?.set
                ? `Set${s.kioskPin.lockedUntil ? `, paused on a tablet until ${day(s.kioskPin.lockedUntil)}` : ''}`
                : 'Not set'}
            </Text>
            <Button
              size="xs"
              variant="light"
              disabled={!s}
              onClick={() =>
                ask('Issue a new kiosk PIN', 'The current kiosk PIN stops working at once.', 'Issue', () =>
                  run(
                    () => workforce.issueKioskPin(employeeId),
                    (r) => ({ title: 'New kiosk PIN', value: r.pin, who: who(r), hint: 'Give it to the person in private.' }),
                  ),
                )
              }
            >
              Issue a new kiosk PIN
            </Button>
          </Stack>
        </Paper>
        <Paper withBorder p="md">
          <Stack gap="xs">
            <Text fw={600}>Badge</Text>
            <Text size="sm" c="dimmed">
              {s?.badge ? `Badge ${s.badge.number}, issued on ${day(s.badge.issuedAt)}` : 'No badge'}
            </Text>
            <Group gap="xs">
              <Button
                size="xs"
                variant="light"
                disabled={!s}
                onClick={() =>
                  ask(
                    'Issue a badge',
                    s?.badge ? 'The current badge stops working at once.' : 'A badge to print for the kiosk camera.',
                    'Issue',
                    () =>
                      run(
                        () => workforce.issueBadge(employeeId),
                        (r) => ({ title: 'New badge', value: r.code, qr: true, who: who(r), hint: 'Print the code on the badge now.' }),
                      ),
                  )
                }
              >
                Issue a badge
              </Button>
              {s?.badge ? (
                <Button
                  size="xs"
                  variant="subtle"
                  color="red"
                  onClick={() =>
                    ask('Revoke the badge', 'The badge stops working at once.', 'Revoke', () =>
                      run(() => workforce.revokeBadge(employeeId)),
                    )
                  }
                >
                  Revoke
                </Button>
              ) : null}
            </Group>
          </Stack>
        </Paper>
        <Paper withBorder p="md">
          <Stack gap="xs">
            <Text fw={600}>Sign-in PIN</Text>
            {!s ? null : !s.account.exists ? (
              <Text size="sm" c="dimmed">
                No Hajiri account yet. Create one under Users first.
              </Text>
            ) : !s.account.employeeOnly ? (
              <Text size="sm" c="dimmed">
                Has more than the employee role, so signs in with a password.
              </Text>
            ) : (
              <>
                <Text size="sm" c="dimmed">
                  {pinState}. Signs in with the employee code and this PIN.
                </Text>
                {hasRole('hr') ? (
                  <Group gap="xs">
                    <Button
                      size="xs"
                      variant="light"
                      onClick={() =>
                        ask('Issue a sign-in PIN', 'Any earlier sign-in PIN stops working at once.', 'Issue', () =>
                          run(
                            () => workforce.issueSignInPin(employeeId),
                            (r) => ({ title: 'New sign-in PIN', value: r.pin, who: who(r), hint: 'Give it to the person in private.' }),
                          ),
                        )
                      }
                    >
                      Issue a sign-in PIN
                    </Button>
                    {s.signInPin ? (
                      <Button
                        size="xs"
                        variant="subtle"
                        color="red"
                        onClick={() =>
                          ask('Remove the sign-in PIN', 'The person then signs in with their password only.', 'Remove', () =>
                            run(() => workforce.removeSignInPin(employeeId)),
                          )
                        }
                      >
                        Remove
                      </Button>
                    ) : null}
                  </Group>
                ) : null}
              </>
            )}
          </Stack>
        </Paper>
      </SimpleGrid>
      <Group justify="space-between">
        <Text fw={600}>Branch device PINs</Text>
        <Button size="xs" variant="light" onClick={() => setPinDrawer({})}>
          Set for a branch
        </Button>
      </Group>
      <DataTable
        rows={s?.devicePins ?? []}
        rowKey={(p) => `${p.branchId}|${p.validFrom}`}
        loading={q.loading}
        emptyTitle="No branch device PINs"
        emptyHint="Terminals can also map people one terminal at a time on the Devices page."
        columns={[
          { key: 'branch', header: 'Branch', render: (p) => p.branchName },
          { key: 'pin', header: 'Terminal user', render: (p) => <Text ff="monospace">{p.pin}</Text> },
          { key: 'from', header: 'From', render: (p) => fmtAd(p.validFrom) },
          { key: 'to', header: 'Until', render: (p) => (p.validTo ? fmtAd(p.validTo) : 'present') },
          {
            key: 'end',
            render: (p) =>
              p.validTo ? null : (
                <Button size="compact-xs" variant="subtle" color="red" onClick={() => setPinDrawer({ ending: p })}>
                  End
                </Button>
              ),
          },
        ]}
      />
      <DevicePinDrawer
        opened={!!pinDrawer}
        ending={pinDrawer?.ending}
        onClose={() => setPinDrawer(null)}
        onSave={async (body) => {
          try {
            if (pinDrawer?.ending) await workforce.endDevicePin(employeeId, body);
            else await workforce.setDevicePin(employeeId, body);
            toast.ok('Saved.');
            setPinDrawer(null);
            await q.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
      <ConfirmDialog
        opened={!!confirm}
        title={confirm?.title}
        message={confirm?.message}
        confirmLabel={confirm?.confirmLabel}
        color="brand"
        onClose={() => setConfirm(null)}
        onConfirm={async () => {
          const action = confirm.action;
          setConfirm(null);
          await action();
        }}
      />
      <Secret secret={secret} onClose={() => setSecret(null)} />
    </Stack>
  );
}
