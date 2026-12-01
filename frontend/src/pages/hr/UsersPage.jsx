import {
  ActionIcon,
  Alert,
  Badge,
  Box,
  Button,
  Chip,
  Code,
  CopyButton,
  Group,
  Menu,
  Modal,
  MultiSelect,
  PasswordInput,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
} from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { Drawer } from '@/components/Panel';
import { IconCheck, IconCopy, IconDots, IconPlus, IconPrinter, IconSearch, IconUsersPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { createPortal } from 'react-dom';
import { auth as authApi, employees as empApi, settings as settingsApi } from '../../api';
import { roles as rolesApi } from '../../api/admin';
import {
  createdText,
  defaultMethod,
  distinctOptions,
  filterCandidates,
  invitedText,
  inviteMethods,
  statusChips,
  userQuery,
} from '../../lib/accounts';
import { security } from '../../api/security';
import { useAuth } from '../../auth/AuthProvider';
import { useCompanies } from '../../auth/CompaniesProvider';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { ROLE_HELP, ROLE_LABEL } from '../../lib/access';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { relativeTime } from '../../lib/format';
import { RESET_METHODS, validUntil } from '../../lib/recovery';
import { roleChanges } from '../../lib/customRoles';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { RolesPanel } from './RolesPanel';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { PersonAvatar } from '../../components/people/PersonAvatar';

const ROLES = ['admin', 'hr', 'manager', 'employee', 'payroll_admin', 'attendance_admin', 'recruiter', 'executive'];
const ROLE_OPTIONS = ROLES.map((r) => ({ value: r, label: ROLE_LABEL[r] }));

/** What HR hands over after a password reset: shown once, never kept by Empora or e-mailed. */
function ResetSecret({ result }) {
  const temporary = result.method === 'temporary';
  const secret = temporary ? result.temporaryPassword : result.resetUrl;
  return (
    <Stack gap="sm">
      <Alert color="yellow" variant="light" radius="md">
        Shown only now. Empora does not keep it and does not send it anywhere, so give it to {result.user.name} in person or by a message
        only they can read.
      </Alert>
      <Text size="sm" fw={500}>
        {temporary ? 'Temporary password' : 'Reset link'}
      </Text>
      <Code
        block
        style={{
          fontSize: temporary ? 20 : 13,
          letterSpacing: temporary ? '0.06em' : undefined,
          whiteSpace: 'pre-wrap',
          overflowWrap: 'anywhere',
        }}
      >
        {secret}
      </Code>
      <CopyButton value={secret}>
        {({ copied, copy }) => (
          <Button
            variant="default"
            size="xs"
            style={{ alignSelf: 'flex-start' }}
            leftSection={copied ? <IconCheck size={14} /> : <IconCopy size={14} />}
            onClick={copy}
          >
            {copied ? 'Copied' : 'Copy'}
          </Button>
        )}
      </CopyButton>
      <Text size="sm" c="dimmed">
        {temporary
          ? `Works for one sign-in, until ${validUntil(result.expiresAt)}. They sign in with ${result.user.email} and this password, then choose their own straight away.`
          : `Works once, until ${validUntil(result.expiresAt)}. It opens a page where they choose their own password, then they sign in with ${result.user.email}.`}{' '}
        If they use two-step sign-in, they still need their code.
      </Text>
    </Stack>
  );
}

/** Sign-in PINs from an invitation: shown once here, and printed one slip per person; Empora keeps only their hash. */
function PinSheet({ pins, company }) {
  return (
    <Stack gap="sm">
      <Alert color="yellow" variant="light" radius="md">
        Shown only now. Print the slips or copy each PIN and hand it over in person. Empora does not keep them and cannot show them again;
        if one is lost, invite that person again for a new PIN.
      </Alert>
      <DataTable
        rows={pins}
        rowKey={(p) => p.userId}
        caption="Sign-in PINs"
        columns={[
          { key: 'name', header: 'Name', render: (p) => p.name },
          { key: 'code', header: 'Employee code', nowrap: true, render: (p) => p.empCode },
          {
            key: 'pin',
            header: 'PIN',
            nowrap: true,
            render: (p) => (
              <Code style={{ fontSize: 16, letterSpacing: '0.08em' }} className="num">
                {p.pin}
              </Code>
            ),
          },
        ]}
      />
      <Text size="sm" c="dimmed">
        They sign in with their employee code or mobile number and this PIN.
      </Text>
      {createPortal(
        <div className="hj-print-area" aria-hidden>
          {pins.map((p) => (
            <section key={p.userId} className="hj-slip">
              <header>
                <strong>{company ?? 'Empora'}</strong>
                <span>Your sign-in</span>
              </header>
              <dl>
                <dt>Name</dt>
                <dd>{p.name}</dd>
                <dt>Employee code</dt>
                <dd>{p.empCode}</dd>
                <dt>PIN</dt>
                <dd>
                  <strong>{p.pin}</strong>
                </dd>
              </dl>
              <p>Sign in with your employee code or mobile number and this PIN. Keep it to yourself.</p>
            </section>
          ))}
        </div>,
        document.body,
      )}
    </Stack>
  );
}

/** Invite one or more people: a set-password link by e-mail, or sign-in PINs to print (AD-7). Sent only from here. */
function InviteModal({ rows, mailConfigured, company, onClose, onDone }) {
  const methods = inviteMethods(rows, mailConfigured);
  const [method, setMethod] = useState(() => defaultMethod(rows, mailConfigured));
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const chosen = methods.find((m) => m.value === method);
  const send = async () => {
    setBusy(true);
    try {
      const r = await authApi.inviteUsers(
        rows.map((x) => x.id),
        method,
      );
      setResult(r);
      toast.ok(invitedText(r, method));
      onDone();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      opened
      onClose={onClose}
      closeOnClickOutside={!result}
      size={result?.pins?.length ? 'lg' : 'md'}
      title={<Text fw={600}>{rows.length === 1 ? `Invite ${rows[0].name}` : `Invite ${rows.length} people`}</Text>}
      centered
    >
      {result ? (
        <Stack>
          {result.pins?.length ? <PinSheet pins={result.pins} company={company} /> : null}
          {method === 'email' && result.invited.length ? (
            <Text size="sm">Each person gets an e-mail with a link to choose their password. The link works once, for a day.</Text>
          ) : null}
          {result.refused.length ? (
            <Alert color="gray" variant="light" title="Not invited">
              {result.refused.map((x) => (
                <Text key={x.userId} size="sm">
                  {x.name ?? 'Unknown account'}: {x.reason}
                </Text>
              ))}
            </Alert>
          ) : null}
          <Group justify="flex-end" gap="xs">
            {result.pins?.length ? (
              <Button variant="default" leftSection={<IconPrinter size={16} stroke={1.6} />} onClick={() => window.print()}>
                Print slips
              </Button>
            ) : null}
            <Button onClick={onClose}>Done</Button>
          </Group>
        </Stack>
      ) : (
        <Stack>
          <Text size="sm" c="dimmed">
            Their account becomes active and they choose how they sign in. Nothing is sent until you press Invite.
          </Text>
          <SegmentedControl
            fullWidth
            value={method}
            onChange={setMethod}
            aria-label="How to invite"
            data={methods.map((m) => ({ value: m.value, label: m.label, disabled: m.disabled }))}
          />
          <Text size="xs" c="dimmed">
            {method === 'email'
              ? 'An e-mail to their login address with a link to choose a password, valid for a day.'
              : 'A 6-digit PIN for each person, shown once to print or hand over. They sign in with their employee code or mobile number.'}
          </Text>
          {methods
            .filter((m) => m.why)
            .map((m) => (
              <Text key={m.value} size="xs" c="dimmed">
                {m.label}: {m.why}
              </Text>
            ))}
          <Group justify="flex-end" gap="xs">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button loading={busy} disabled={!chosen || chosen.disabled} onClick={send}>
              Invite
            </Button>
          </Group>
        </Stack>
      )}
    </Modal>
  );
}

/** "Create accounts": pending accounts with the employee role for employees without one. Nobody is invited. */
function CreateAccountsDrawer({ opened, onClose, onDone }) {
  const cands = useQuery(() => (opened ? authApi.userCandidates() : Promise.resolve(null)), [opened]);
  const [branch, setBranch] = useState(null);
  const [department, setDepartment] = useState(null);
  const [text, setText] = useState('');
  const [sel, setSel] = useState(new Set());
  const [busy, setBusy] = useState(false);
  const all = cands.data?.employees ?? [];
  const rows = filterCandidates(all, { branch, department, q: text });
  const create = async () => {
    setBusy(true);
    try {
      const r = await authApi.createAccounts([...sel]);
      toast.ok(createdText(r));
      setSel(new Set());
      onDone();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened={opened} onClose={onClose} title="Create accounts" position="right" size="xl">
      <Stack gap="md">
        <Text size="sm" c="dimmed">
          Active employees without an account. Each gets a pending account with the employee role; nobody can sign in, and nothing is sent,
          until you invite them. The login is their work e-mail, or their employee code when they have none.
        </Text>
        <Group gap="sm" wrap="wrap">
          <TextInput
            placeholder="Search name or code"
            leftSection={<IconSearch size={14} />}
            value={text}
            onChange={(e) => setText(e.currentTarget.value)}
            aria-label="Search employees"
          />
          <Select
            placeholder="All branches"
            clearable
            data={distinctOptions(all, 'branch')}
            value={branch}
            onChange={setBranch}
            aria-label="Branch"
          />
          <Select
            placeholder="All departments"
            clearable
            data={distinctOptions(all, 'department')}
            value={department}
            onChange={setDepartment}
            aria-label="Department"
          />
        </Group>
        <DataTable
          rows={rows}
          rowKey={(r) => r.employeeId}
          caption="Employees without an account"
          loading={cands.loading}
          error={cands.error}
          emptyTitle="Everyone has an account"
          selectable
          selected={sel}
          onSelect={setSel}
          pageSize={100}
          columns={[
            { key: 'name', header: 'Name', sortValue: (r) => r.name, render: (r) => r.name },
            { key: 'code', header: 'Code', nowrap: true, sortValue: (r) => r.empCode, render: (r) => r.empCode },
            { key: 'branch', header: 'Branch', sortValue: (r) => r.branch, render: (r) => r.branch ?? '—' },
            { key: 'dept', header: 'Department', sortValue: (r) => r.department, render: (r) => r.department ?? '—' },
            {
              key: 'login',
              header: 'Login',
              render: (r) => (
                <Text size="sm" c={r.canReceiveMail ? 'inherit' : 'dimmed'} style={{ overflowWrap: 'anywhere' }}>
                  {r.canReceiveMail ? r.login : 'Employee code or mobile'}
                </Text>
              ),
            },
          ]}
        />
        <Group justify="flex-end" gap="xs">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!sel.size} onClick={create}>
            {sel.size === 1 ? 'Create 1 account' : `Create ${sel.size} accounts`}
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}

/** Change the login of an account (Rigo's "Edit RigoID"): audited, and the person is signed out everywhere. */
function ChangeLoginModal({ user, onClose, onDone }) {
  const [email, setEmail] = useState(user.email);
  const [busy, setBusy] = useState(false);
  return (
    <Modal opened onClose={onClose} title={<Text fw={600}>Change login</Text>} centered>
      <Stack>
        <Text size="sm" c="dimmed">
          {user.name} signs in with the new login from now on and is signed out everywhere. The change is kept in the audit log.
        </Text>
        <TextInput label="Login e-mail" type="email" value={email} onChange={(e) => setEmail(e.currentTarget.value)} />
        <Group justify="flex-end" gap="xs">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button
            loading={busy}
            disabled={!email.includes('@') || email.trim().toLowerCase() === user.email.toLowerCase()}
            onClick={async () => {
              setBusy(true);
              try {
                await authApi.updateUser(user.id, { email: email.trim() });
                toast.ok(`${user.name} now signs in with ${email.trim().toLowerCase()}.`);
                onDone();
                onClose();
              } catch (e) {
                toast.err(e);
              } finally {
                setBusy(false);
              }
            }}
          >
            Change login
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

export default function UsersPage() {
  const { hasRole, user: me } = useAuth();
  const [status, setStatus] = useState('active');
  const [search, setSearch] = useState('');
  const [debounced] = useDebouncedValue(search, 300);
  const [branchId, setBranchId] = useState(null);
  const [creating, setCreating] = useState(false);
  const [inviting, setInviting] = useState(null);
  const [loginFor, setLoginFor] = useState(null);
  const [picked, setPicked] = useState(new Set());
  const branches = useQuery(() => settingsApi.branches(), []);
  const branchOptions = (branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }));
  const { active: activeCompany } = useCompanies() ?? {};
  const [resetFor, setResetFor] = useState(null);
  const [resetReason, setResetReason] = useState('');
  // Password reset (docs/security/remediation/account-recovery.md): the row, the method, the reason, the one-time answer.
  const [pwFor, setPwFor] = useState(null);
  const [pwMethod, setPwMethod] = useState('temporary');
  const [pwReason, setPwReason] = useState('');
  const [pwBusy, setPwBusy] = useState(false);
  const [pwResult, setPwResult] = useState(null);
  const openPasswordReset = (u) => {
    setPwFor(u);
    setPwMethod('temporary');
    setPwReason('');
    setPwResult(null);
  };
  const closePasswordReset = () => {
    setPwFor(null);
    setPwResult(null);
  };
  const submitPasswordReset = async () => {
    if (!pwFor) return;
    setPwBusy(true);
    try {
      setPwResult(await authApi.resetUserPassword(pwFor.id, pwMethod, pwReason.trim()));
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setPwBusy(false);
    }
  };
  const q = useQuery(() => authApi.users(userQuery({ status, q: debounced, branchId })), [status, debounced, branchId]);
  const isHr = hasRole('hr');
  const pendingRows = (q.data?.users ?? []).filter((u) => picked.has(u.id) && u.can_invite);
  // Users or Roles (AD-10); /settings/users?tab=roles opens the roles.
  const [f, setUrl] = useUrlFilters({ tab: 'users' });
  const tab = f.tab === 'roles' ? 'roles' : 'users';
  const customRoles = useQuery(() => rolesApi.list(), []);
  // The Roles tab picks holders from every active user, whatever the Users tab's chips, search and branch show.
  const everyone = useQuery(() => (tab === 'roles' ? authApi.users({ status: 'active' }) : Promise.resolve(null)), [tab]);
  const roleOptions = (u) =>
    (customRoles.data?.roles ?? [])
      .filter((r) => r.status === 'active' || (u.custom_roles ?? []).some((c) => c.id === r.id))
      .map((r) => ({ value: r.id, label: r.status === 'active' ? r.name : `${r.name} (disabled)` }));
  const setCustomRoles = async (u, chosen) => {
    const { add, remove } = roleChanges(
      (u.custom_roles ?? []).map((c) => c.id),
      chosen,
    );
    try {
      for (const id of add) await rolesApi.assign(id, [u.id]);
      for (const id of remove) await rolesApi.unassign(id, [u.id]);
      await Promise.all([q.reload(), customRoles.reload()]);
    } catch (e) {
      toast.err(e);
      await Promise.all([q.reload(), customRoles.reload()]);
    }
  };
  const [open, setOpen] = useState(false);
  const [email, setEmail] = useState('');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [roles, setRoles] = useState(['employee']);
  const [employeeId, setEmployeeId] = useState(null);
  const [busy, setBusy] = useState(false);
  const isAdmin = hasRole('admin');
  const emps = useQuery(() => empApi.list({ status: 'active' }), []);
  const empName = new Map((emps.data?.employees ?? []).map((e) => [e.id, `${e.name_en} (${e.emp_code})`]));
  // An employee record belongs to one sign-in, so records linked to someone else are shown but cannot be picked.
  const employeeOptions = (u) => {
    const taken = new Set((q.data?.users ?? []).filter((x) => x.id !== u.id && x.employee_id).map((x) => x.employee_id));
    return (emps.data?.employees ?? []).map((e) => ({
      value: e.id,
      label: `${e.name_en} (${e.emp_code})`,
      disabled: taken.has(e.id),
    }));
  };
  return (
    <Stack gap="md">
      <PageHeader
        title="Users & roles"
        subtitle="Who can sign in and what they can do. Employees see only their own data, managers approve for their team, HR runs attendance, leave and payroll."
        actions={
          <Group gap="xs">
            {isHr && tab === 'users' ? (
              <Button variant="default" leftSection={<IconUsersPlus size={16} stroke={1.6} />} onClick={() => setCreating(true)}>
                Create accounts
              </Button>
            ) : null}
            {isAdmin && tab === 'users' ? (
              <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setOpen(true)}>
                Add user
              </Button>
            ) : null}
          </Group>
        }
      />
      <SegmentedControl
        value={tab}
        onChange={(v) => setUrl({ tab: v })}
        aria-label="Users or roles"
        style={{ alignSelf: 'flex-start' }}
        data={[
          { value: 'users', label: 'Users' },
          { value: 'roles', label: 'Roles' },
        ]}
      />
      {tab === 'roles' ? <RolesPanel q={customRoles} users={everyone.data?.users ?? []} isAdmin={isAdmin} /> : null}
      <Box display={tab === 'users' ? undefined : 'none'}>
        <Stack gap="md">
          <Group gap="sm" wrap="wrap" justify="space-between">
            <Chip.Group
              multiple={false}
              value={status}
              onChange={(v) => {
                setStatus(v);
                setPicked(new Set());
              }}
            >
              <Group gap="xs" wrap="wrap" role="radiogroup" aria-label="Show users by status">
                {statusChips(q.data?.counts).map((c) => (
                  <Chip key={c.value} value={c.value}>
                    <span className="hj-chip">
                      {c.label} <span className="hj-count num">{c.count}</span>
                    </span>
                  </Chip>
                ))}
              </Group>
            </Chip.Group>
            <Group gap="xs" wrap="wrap">
              <TextInput
                placeholder="Name, login, code or phone"
                leftSection={<IconSearch size={14} />}
                value={search}
                onChange={(e) => setSearch(e.currentTarget.value)}
                aria-label="Search users"
              />
              <Select
                placeholder="All branches"
                clearable
                data={branchOptions}
                value={branchId}
                onChange={setBranchId}
                aria-label="Branch"
              />
            </Group>
          </Group>
          <DataTable
            rows={q.data?.users ?? []}
            rowKey={(u) => u.id}
            caption="Users"
            defaultSort={{ key: 'name', dir: 'asc' }}
            pageSize={50}
            columnsId="users"
            loading={q.loading}
            error={q.error}
            emptyTitle={status === 'pending' ? 'Nobody is waiting for an invitation' : 'No users here'}
            {...(isAdmin ? { emptyHint: 'Add a user so they can sign in.' } : {})}
            {...(isHr && status === 'pending'
              ? {
                  selectable: true,
                  selected: picked,
                  onSelect: setPicked,
                  bulkBar: (
                    <Button size="xs" disabled={!pendingRows.length} onClick={() => setInviting(pendingRows)}>
                      Invite {pendingRows.length}
                    </Button>
                  ),
                }
              : {})}
            columns={[
              {
                key: 'name',
                header: 'Name',
                minWidth: 240,
                sortValue: (u) => u.name,
                render: (u) => (
                  <Group gap="sm" wrap="nowrap">
                    <PersonAvatar name={u.name} size={32} />
                    <div style={{ minWidth: 0 }}>
                      <Text size="sm" fw={500} style={{ overflowWrap: 'anywhere' }}>
                        {u.name}
                      </Text>
                      <Text size="xs" c="dimmed" style={{ overflowWrap: 'anywhere' }}>
                        {u.email}
                      </Text>
                    </div>
                  </Group>
                ),
              },
              {
                key: 'code',
                header: 'Code',
                nowrap: true,
                defaultHidden: true,
                sortValue: (u) => u.emp_code,
                render: (u) => u.emp_code ?? '—',
              },
              {
                key: 'roles',
                header: 'Roles',
                width: 140,
                minWidth: 140,
                sortValue: (u) => u.roles.map((r) => ROLE_LABEL[r] ?? r).join(', '),
                render: (u) => (
                  <Stack gap={4}>
                    {isAdmin ? (
                      <MultiSelect
                        size="xs"
                        data={ROLE_OPTIONS}
                        value={u.roles}
                        aria-label={`Roles for ${u.name}`}
                        onChange={async (v) => {
                          if (!v.length) {
                            toast.info('A user needs at least one role. Disable the user instead.');
                            return;
                          }
                          try {
                            await authApi.updateUser(u.id, { roles: v });
                            await q.reload();
                          } catch (e) {
                            toast.err(e);
                          }
                        }}
                      />
                    ) : (
                      <Text size="sm">{u.roles.map((r) => ROLE_LABEL[r] ?? r).join(', ')}</Text>
                    )}
                    {isAdmin && (customRoles.data?.roles ?? []).length ? (
                      // The company's own roles (AD-10): added on top of the built-in roles from the next request.
                      <MultiSelect
                        size="xs"
                        placeholder="Custom roles"
                        data={roleOptions(u)}
                        value={(u.custom_roles ?? []).map((c) => c.id)}
                        aria-label={`Custom roles for ${u.name}`}
                        onChange={(v) => void setCustomRoles(u, v)}
                      />
                    ) : (u.custom_roles ?? []).length ? (
                      <Text size="xs" c="dimmed">
                        {u.custom_roles.map((c) => (c.status === 'active' ? c.name : `${c.name} (disabled)`)).join(', ')}
                      </Text>
                    ) : null}
                  </Stack>
                ),
              },
              {
                key: 'emp',
                header: 'Employee record',
                width: 150,
                minWidth: 150,
                sortValue: (u) => (u.employee_id ? (empName.get(u.employee_id) ?? 'Linked') : null),
                render: (u) =>
                  isAdmin && !u.membership ? (
                    // Linking is what lets someone clock in, see their attendance, apply for leave and read payslips.
                    <Select
                      size="xs"
                      searchable
                      clearable
                      placeholder="Not linked"
                      aria-label={`Employee record for ${u.name}`}
                      value={u.employee_id ?? null}
                      data={employeeOptions(u)}
                      nothingFoundMessage="No employee matches that search"
                      onChange={async (v) => {
                        try {
                          await authApi.updateUser(u.id, { employeeId: v ?? null });
                          toast.ok(v ? `${u.name} is linked to their employee record.` : `${u.name} is no longer linked.`);
                          await q.reload();
                        } catch (e) {
                          toast.err(e);
                        }
                      }}
                    />
                  ) : u.employee_id ? (
                    <Text size="sm">{empName.get(u.employee_id) ?? 'Linked'}</Text>
                  ) : (
                    <Text size="sm" c="dimmed">
                      Not linked
                    </Text>
                  ),
              },
              {
                key: 'branch',
                header: 'Branch',
                nowrap: true,
                defaultHidden: true,
                sortValue: (u) => u.branch,
                render: (u) => u.branch ?? '—',
              },
              {
                key: 'phone',
                header: 'Phone',
                nowrap: true,
                defaultHidden: true,
                sortValue: (u) => u.phone,
                render: (u) => u.phone ?? '—',
              },
              {
                key: 'pwchanged',
                header: 'Password changed',
                nowrap: true,
                defaultHidden: true,
                sortValue: (u) => u.password_changed_at,
                sortFirst: 'desc',
                render: (u) => (
                  <Text size="sm" c={u.password_changed_at ? 'inherit' : 'dimmed'}>
                    {u.password_changed_at ? relativeTime(u.password_changed_at) : 'Not recorded'}
                  </Text>
                ),
              },
              {
                key: 'last',
                header: 'Last sign-in',
                nowrap: true,
                minWidth: 110,
                sortValue: (u) => u.last_login_at,
                sortFirst: 'desc',
                render: (u) => (
                  <Text size="sm" c={u.last_login_at ? 'inherit' : 'dimmed'} style={{ whiteSpace: 'nowrap' }}>
                    {u.last_login_at ? relativeTime(u.last_login_at) : 'Never'}
                  </Text>
                ),
              },
              {
                key: 'two',
                header: 'Two-step',
                nowrap: true,
                sortValue: (u) => (u.two_factor ? 1 : 0),
                render: (u) => (
                  <Group gap={6} wrap="nowrap">
                    {u.two_factor ? (
                      <Badge size="sm" color="teal" variant="light">
                        On
                      </Badge>
                    ) : (
                      <Text size="sm" c="dimmed">
                        Off
                      </Text>
                    )}
                    {isAdmin && u.two_factor && u.id !== me?.id ? (
                      <Button
                        size="compact-xs"
                        variant="subtle"
                        onClick={() => {
                          setResetFor(u);
                          setResetReason('');
                        }}
                      >
                        Reset
                      </Button>
                    ) : null}
                  </Group>
                ),
              },
              {
                key: 'status',
                header: 'Status',
                nowrap: true,
                sortValue: (u) => u.status,
                render: (u) => <StatusBadge status={u.status} />,
              },
              {
                key: 'a',
                header: '',
                align: 'right',
                render: (u) => {
                  const setStatus = async (status) => {
                    try {
                      await authApi.updateUser(u.id, { status });
                      await q.reload();
                    } catch (e) {
                      toast.err(e);
                    }
                  };
                  const canInvite = u.can_invite;
                  const canReset = u.can_reset_password && u.status === 'active';
                  const canLogin = isAdmin && !u.membership && u.id !== me?.id;
                  const canDisable = isAdmin;
                  if (!canInvite && !canReset && !canLogin && !canDisable) return null;
                  return (
                    <Menu position="bottom-end" withinPortal>
                      <Menu.Target>
                        <ActionIcon variant="subtle" color="gray" aria-label={`More actions for ${u.name}`}>
                          <IconDots size={18} stroke={1.6} />
                        </ActionIcon>
                      </Menu.Target>
                      <Menu.Dropdown>
                        {canInvite ? (
                          <Menu.Item onClick={() => setInviting([u])}>{u.status === 'pending' ? 'Invite' : 'Invite again'}</Menu.Item>
                        ) : null}
                        {canReset ? <Menu.Item onClick={() => openPasswordReset(u)}>Reset password</Menu.Item> : null}
                        {canLogin ? <Menu.Item onClick={() => setLoginFor(u)}>Change login</Menu.Item> : null}
                        {isAdmin && u.status === 'pending' ? (
                          <Menu.Item color="red" onClick={() => setStatus('disabled')}>
                            Disable
                          </Menu.Item>
                        ) : null}
                        {isAdmin && u.status !== 'pending' ? (
                          <Menu.Item
                            color={u.status === 'active' ? 'red' : undefined}
                            onClick={() => setStatus(u.status === 'active' ? 'disabled' : 'active')}
                          >
                            {u.status === 'active' ? 'Disable' : 'Activate'}
                          </Menu.Item>
                        ) : null}
                      </Menu.Dropdown>
                    </Menu>
                  );
                },
              },
            ]}
          />
        </Stack>
      </Box>
      <CreateAccountsDrawer opened={creating} onClose={() => setCreating(false)} onDone={() => q.reload()} />
      {inviting ? (
        <InviteModal
          rows={inviting}
          mailConfigured={!!q.data?.mailConfigured}
          company={activeCompany?.name ?? null}
          onClose={() => setInviting(null)}
          onDone={() => {
            setPicked(new Set());
            q.reload();
          }}
        />
      ) : null}
      {loginFor ? <ChangeLoginModal user={loginFor} onClose={() => setLoginFor(null)} onDone={() => q.reload()} /> : null}
      <Modal opened={!!resetFor} onClose={() => setResetFor(null)} title={<Text fw={600}>Reset two-step sign-in</Text>} centered>
        <Stack>
          <Text size="sm" c="dimmed">
            For a lost or replaced phone. {resetFor?.name} is signed out everywhere and signs in with their password only until they set
            two-step sign-in up again (straight away if their role requires it).
          </Text>
          <TextInput
            label="Reason"
            description="Kept in the audit log."
            value={resetReason}
            onChange={(e) => setResetReason(e.currentTarget.value)}
            placeholder="Lost phone"
          />
          <Group justify="flex-end">
            <Button
              color="red"
              disabled={resetReason.trim().length < 3}
              onClick={async () => {
                if (!resetFor) return;
                try {
                  await security.resetUser(resetFor.id, resetReason.trim());
                  toast.ok(`Two-step sign-in reset for ${resetFor.name}.`);
                  setResetFor(null);
                  await q.reload();
                } catch (e) {
                  toast.err(e);
                }
              }}
            >
              Reset
            </Button>
          </Group>
        </Stack>
      </Modal>
      <Modal
        opened={!!pwFor}
        onClose={closePasswordReset}
        closeOnClickOutside={!pwResult}
        title={<Text fw={600}>{pwResult ? `New password for ${pwFor?.name}` : 'Reset password'}</Text>}
        centered
      >
        {pwResult ? (
          <Stack>
            <ResetSecret result={pwResult} />
            <Group justify="flex-end">
              <Button onClick={closePasswordReset}>Done</Button>
            </Group>
          </Stack>
        ) : (
          <Stack>
            <Text size="sm" c="dimmed">
              For someone who forgot their password and cannot reset it by email. {pwFor?.name}&apos;s current password stops working at
              once and they are signed out everywhere. Their two-step sign-in is not changed.
            </Text>
            <SegmentedControl
              fullWidth
              value={pwMethod}
              onChange={setPwMethod}
              aria-label="How to reset"
              data={RESET_METHODS.map((m) => ({ value: m.value, label: m.label }))}
            />
            <Text size="xs" c="dimmed">
              {RESET_METHODS.find((m) => m.value === pwMethod)?.help}
            </Text>
            <TextInput
              label="Reason"
              description="Kept in the audit log, with how you checked who they are."
              value={pwReason}
              onChange={(e) => setPwReason(e.currentTarget.value)}
              placeholder="Forgot password; checked their ID card at the HR desk"
            />
            <Group justify="flex-end" gap="xs">
              <Button variant="default" onClick={closePasswordReset}>
                Cancel
              </Button>
              <Button color="red" loading={pwBusy} disabled={pwReason.trim().length < 3} onClick={submitPasswordReset}>
                Reset password
              </Button>
            </Group>
          </Stack>
        )}
      </Modal>
      <Drawer opened={open} onClose={() => setOpen(false)} title="Add user" position="right" size="md">
        <Stack gap="md">
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <TextInput label="Full name" value={name} onChange={(e) => setName(e.currentTarget.value)} required />
            <TextInput label="Email" type="email" value={email} onChange={(e) => setEmail(e.currentTarget.value)} required />
          </SimpleGrid>
          <PasswordInput
            label="Temporary password"
            description="At least 12 characters. They will be asked to change it at first sign-in."
            value={password}
            onChange={(e) => setPassword(e.currentTarget.value)}
            required
            {...(password.length > 0 && password.length < 12
              ? { error: `${12 - password.length} more ${12 - password.length === 1 ? 'character' : 'characters'} needed` }
              : {})}
          />
          <MultiSelect
            label="Roles"
            description="Combine roles if someone does more than one job."
            data={ROLE_OPTIONS}
            value={roles}
            onChange={setRoles}
          />
          {roles.map((r) => (
            <Text key={r} size="xs" c="dimmed">
              {ROLE_LABEL[r]}: {ROLE_HELP[r]}
            </Text>
          ))}
          <EmployeePicker
            label="Employee record"
            description="Optional. Links this sign-in to an employee so they can see their own attendance and payslips."
            value={employeeId}
            onChange={setEmployeeId}
          />
          <Group justify="flex-end" gap="xs">
            <Button variant="default" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button
              loading={busy}
              disabled={!email || !name || password.length < 12 || !roles.length}
              onClick={async () => {
                setBusy(true);
                try {
                  await authApi.createUser({ email, name, password, roles: roles, ...(employeeId ? { employeeId } : {}) });
                  toast.ok('User added.');
                  setOpen(false);
                  setEmail('');
                  setName('');
                  setPassword('');
                  await q.reload();
                } catch (e) {
                  toast.err(e);
                } finally {
                  setBusy(false);
                }
              }}
            >
              Add user
            </Button>
          </Group>
        </Stack>
      </Drawer>
    </Stack>
  );
}
