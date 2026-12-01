import { Button, Divider, Group, Paper, Select, Stack, Text, Textarea } from '@mantine/core';
import { IconDoorExit } from '@tabler/icons-react';
import { useState } from 'react';
import { lifecycle } from '../../api/lifecycle';
import { people } from '../../api/people';
import { DateField } from '../../components/BsDatePicker';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { reasonTexts } from '../../lib/careerEvents';
import { addDays, fmtAd, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { exitStatusBadge, InterviewForm } from './ExitsPage';

const ICON = { size: 16, stroke: 1.6 };

/** Resign, follow the notice and clearance, fill in the exit interview, and see the company assets you hold. */
export function Leaving() {
  const q = useQuery(() => lifecycle.myExits(), []);
  const assets = useQuery(() => lifecycle.myAssets(), []);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  // The company's separation reasons (the events and reasons catalogue, AD-13); none set up: the select is left out.
  const exitReasons = useQuery(() => people.eventReasons({ kind: 'separation' }), [], { enabled: !!form });
  const reasonChoices = reasonTexts(exitReasons.data?.reasons);
  const policy = q.data?.policy;
  // The Labour Act's notice for this person's length of service (Sec 144), when the rule is in force; else the company's.
  const notice = q.data?.notice ?? null;
  const required = notice?.days ?? policy?.noticeDays ?? 0;
  const current = q.data?.exits.find((x) => ['pending', 'accepted'].includes(x.status));
  const today = todayNpt();
  const given = form?.lwd ? Math.round((Date.parse(form.lwd) - Date.parse(today)) / 86_400_000) : 0;
  const shortfall = form?.lwd ? Math.max(0, required - given) : 0;
  const belowCompany = form?.lwd && notice && policy && !shortfall && given < policy.noticeDays;
  const resign = async () => {
    if (!form?.lwd) return;
    setBusy(true);
    try {
      await lifecycle.resign({ proposedLastWorkingDay: form.lwd, reasonCategory: form.reasonCategory, reason: form.reason.trim() || null });
      toast.ok('Your resignation was sent to your manager.');
      setForm(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const withdraw = async () => {
    if (!current) return;
    try {
      await lifecycle.withdraw(current.id);
      toast.ok('Resignation withdrawn.');
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Stack gap="md">
      {(assets.data?.assets ?? []).length ? (
        <div>
          <SectionTitle hint="Return these to HR before your last day.">Company assets with you</SectionTitle>
          <Paper withBorder p="sm">
            <Stack gap={6}>
              {assets.data.assets.map((a) => (
                <Group key={a.id} justify="space-between">
                  <Text size="sm">
                    {a.name}{' '}
                    <Text span size="xs" c="dimmed" ff="monospace">
                      {a.tag}
                    </Text>
                  </Text>
                  <Text size="xs" c="dimmed">
                    since {fmtAd(a.assigned_on)}
                  </Text>
                </Group>
              ))}
            </Stack>
          </Paper>
        </div>
      ) : null}
      <div>
        <SectionTitle hint="Resignations go to your manager and then HR.">Leaving the company</SectionTitle>
        {current ? (
          <Paper withBorder p="md">
            <Stack gap="sm">
              <Group justify="space-between">
                {exitStatusBadge(current.status)}
                {current.status === 'pending' ? (
                  <Button size="xs" variant="subtle" color="gray" onClick={withdraw}>
                    Withdraw resignation
                  </Button>
                ) : null}
              </Group>
              <Text size="sm">
                Last working day: <b>{fmtAd(current.accepted_lwd ?? current.proposed_lwd)}</b>
              </Text>
              {current.status === 'pending' && current.accept_by ? (
                <Text size="sm" c="dimmed">
                  The company answers by {fmtAd(current.accept_by)}. If it does not, your resignation counts as accepted from the next day
                  (Labour Act 2074 Sec 141).
                </Text>
              ) : null}
              {current.status === 'accepted' && current.tasks_total ? (
                <Text size="sm" c="dimmed">
                  Clearance: {current.tasks_done} of {current.tasks_total} done. Your own tasks are on Home.
                </Text>
              ) : null}
              {current.status === 'accepted' && policy?.selfExitInterview && !current.interview_done ? (
                <>
                  <Divider label="Exit interview (only HR reads this)" labelPosition="left" />
                  <InterviewForm
                    exitId={current.id}
                    onDone={() => {
                      void q.reload();
                    }}
                  />
                </>
              ) : null}
              {current.interview_done ? (
                <Text size="sm" c="dimmed">
                  Thank you for completing the exit interview.
                </Text>
              ) : null}
            </Stack>
          </Paper>
        ) : form ? (
          <Paper withBorder p="md">
            <Stack>
              <DateField
                label="Proposed last working day"
                value={form.lwd}
                onChange={(v) => setForm({ ...form, lwd: v })}
                minDate={today}
                required
              />
              {notice ? (
                <Text size="sm" c="dimmed">
                  The Labour Act asks for at least {notice.days} {notice.days === 1 ? "day's" : "days'"} notice for {notice.service} (
                  {notice.citation}).
                  {policy && policy.noticeDays > notice.days ? ` The company asks for ${policy.noticeDays} days.` : ''}
                </Text>
              ) : null}
              {form.lwd && shortfall ? (
                <Text size="sm" c="orange">
                  That is {shortfall} {shortfall === 1 ? 'day' : 'days'} short of the {required}-day notice
                  {notice ? ' the Labour Act asks. The company may deduct the pay for those days (Sec 144(3)).' : '.'} Your manager and HR
                  will see this.
                </Text>
              ) : null}
              {belowCompany ? (
                <Text size="sm" c="dimmed">
                  This meets the Labour Act's notice but is shorter than the {policy.noticeDays} days the company asks for.
                </Text>
              ) : null}
              {reasonChoices.length ? (
                <Select
                  label="Main reason (optional)"
                  clearable
                  value={form.reasonCategory}
                  onChange={(v) => setForm({ ...form, reasonCategory: v })}
                  data={reasonChoices}
                />
              ) : null}
              <Textarea
                label="Anything you want to add (optional)"
                value={form.reason}
                onChange={(e) => setForm({ ...form, reason: e.currentTarget.value })}
                autosize
                minRows={2}
              />
              <Group justify="flex-end">
                <Button variant="default" onClick={() => setForm(null)}>
                  Cancel
                </Button>
                <Button color="red" loading={busy} disabled={!form.lwd} onClick={resign}>
                  Submit resignation
                </Button>
              </Group>
            </Stack>
          </Paper>
        ) : (
          <Button
            variant="default"
            leftSection={<IconDoorExit {...ICON} />}
            onClick={() =>
              setForm({
                lwd: policy ? addDays(today, Math.max(notice?.days ?? 0, policy.noticeDays)) : null,
                reasonCategory: null,
                reason: '',
              })
            }
          >
            Resign
          </Button>
        )}
      </div>
    </Stack>
  );
}

/**
 * Leaving the company, for the employee: its own page under Ask HR, so resigning does not depend on the Help desk
 * module (audit 04 §13 B8). It needs the Onboarding, exits & assets module, which the resignation API belongs to.
 */
export default function MyLeavingPage() {
  return (
    <Stack gap="lg">
      <PageHeader title="Leaving the company" subtitle="Resign, follow your notice and clearance, and see the company assets you hold." />
      <Leaving />
    </Stack>
  );
}
