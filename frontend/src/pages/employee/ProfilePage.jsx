import { Button, Group, Text } from '@mantine/core';
import { IconChevronRight, IconKey } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { employees as empApi, leave as leaveApi } from '../../api';
import { useAuth } from '../../auth/AuthProvider';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { todayNpt } from '../../lib/format';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { people } from '../../api/people';
import { MyChangeRequests } from '../../components/people/MyChangeRequests';
import { ProfileSections } from '../../components/people/ProfileSections';
import { CareerStory } from '../../components/profile/CareerStory';
import { FactsCard } from '../../components/profile/Facts';
import { GlanceTiles } from '../../components/profile/GlanceTiles';
import { LeaveRings } from '../../components/profile/LeaveRings';
import { ProfileHero, ProfileHeroSkeleton } from '../../components/profile/ProfileHero';
import { ProfilePhoto } from '../../components/profile/ProfilePhoto';
import { EmployeeJobTab } from '../people/EmployeeJobTab';

const ROLE = { admin: 'Admin', hr: 'HR', manager: 'Manager', employee: 'Employee' };
const REGIME = { ssf: 'Social Security Fund (SSF)', pf: 'Provident Fund (PF)', none: 'None' };
// How many steps of the career show before "Show all".
const CAREER_STEPS = 5;

export default function ProfilePage() {
  const { user } = useAuth();
  const canOpen = useCanOpen();
  const empId = user?.employeeId;
  const mine = { enabled: !!empId };
  const emp = useQuery(() => empApi.get(empId), [empId], mine);
  const e = emp.data?.employee;
  const card = useQuery(() => people.card(empId), [empId], mine);
  const requests = useQuery(() => people.myRequests(), [empId], mine);
  const career = useQuery(() => people.career(empId), [empId], mine);
  const assignments = useQuery(() => empApi.assignments(empId), [empId], mine);
  const balances = useQuery(() => leaveApi.balances(empId), [empId], mine);
  const today = todayNpt();
  const person = card.data?.person;
  const open = (path) => (canOpen(path.split('?')[0]) ? path : undefined);

  const account = [
    { label: 'Email', value: user?.email, wide: true },
    { label: 'Roles', value: user?.roles.map((r) => ROLE[r] ?? r).join(', ') },
    ...(e
      ? [
          { label: 'Employee code', value: <span className="num">{e.emp_code}</span> },
          { label: 'Retirement scheme', value: REGIME[e.regime] ?? e.regime },
          {
            label: 'Bank account',
            value: e.bank_code ? (
              <>
                {e.bank_code}, ending <span className="num">{e.bank_account_last4 ?? '—'}</span>
              </>
            ) : null,
          },
        ]
      : []),
  ];

  return (
    <div className="hj-pf">
      <PageHeader title="Profile" subtitle="Your account and employment details. Ask HR if anything here is wrong." />

      {empId && !e && !emp.error ? (
        <ProfileHeroSkeleton />
      ) : (
        <ProfileHero
          order={2}
          employee={e}
          name={user?.name}
          line={e ? null : user?.email}
          today={today}
          photo={
            person ? (
              <ProfilePhoto
                id={person.id}
                name={person.name_en}
                hasAvatar={person.has_avatar}
                editable
                self
                onChanged={() => void card.reload()}
              />
            ) : (
              <ProfilePhoto name={user?.name} />
            )
          }
        />
      )}

      {e ? (
        <>
          <GlanceTiles
            employeeId={empId}
            employee={e}
            balances={balances}
            today={today}
            links={{ attendance: open('/me/attendance'), late: open('/me/attendance?show=late'), leave: open('/me/leave') }}
          />
          <LeaveRings
            className="hj-pf-rise"
            style={{ '--hj-pf-i': 5 }}
            balances={balances}
            action={
              open('/me/leave') ? (
                <Button
                  component={Link}
                  to="/me/leave"
                  variant="subtle"
                  size="compact-sm"
                  rightSection={<IconChevronRight size={15} stroke={1.8} />}
                >
                  Time off
                </Button>
              ) : null
            }
          />
          <CareerStory
            className="hj-pf-rise"
            style={{ '--hj-pf-i': 6 }}
            employeeId={empId}
            employee={e}
            events={career.data?.events}
            assignments={assignments.data?.assignments}
            loading={career.loading}
            error={career.error}
            today={today}
            limit={CAREER_STEPS}
            title="My career"
          />
        </>
      ) : null}

      <FactsCard className="hj-pf-rise" style={{ '--hj-pf-i': 7 }} title="Account" groups={[{ key: 'account', facts: account }]} />

      {empId ? (
        <>
          <EmployeeJobTab employeeId={empId} compact />
          <div>
            <SectionTitle hint="Something wrong or out of date? Request a change and HR will review it.">My details</SectionTitle>
            <ProfileSections employeeId={empId} mode="self" onRequested={() => void requests.reload()} />
          </div>
          {requests.data?.requests.length ? (
            <div>
              <SectionTitle>My change requests</SectionTitle>
              <MyChangeRequests q={requests} onChanged={() => void requests.reload()} />
            </div>
          ) : null}
        </>
      ) : null}

      <section className="hj-pf-card" aria-labelledby="pf-security">
        <div className="hj-pf-card-head">
          <h2 className="hj-pf-card-title" id="pf-security">
            Security
          </h2>
        </div>
        <Group justify="space-between" wrap="wrap" gap="sm">
          <div>
            <Text size="sm" fw={500}>
              Password
            </Text>
            <Text size="sm" c="dimmed">
              Changing it signs you out on every device.
            </Text>
          </div>
          <Button component={Link} to="/change-password" variant="default" leftSection={<IconKey size={16} stroke={1.6} />}>
            Change password
          </Button>
        </Group>
      </section>
    </div>
  );
}
