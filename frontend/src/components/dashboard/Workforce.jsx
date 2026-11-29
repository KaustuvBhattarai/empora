import { SegmentedControl } from '@mantine/core';
import {
  IconBeach,
  IconCalendarDue,
  IconCash,
  IconChevronRight,
  IconClockPlus,
  IconDoorExit,
  IconFileTime,
  IconLuggage,
  IconMail,
  IconMessageReport,
  IconReceipt,
  IconReceiptRefund,
  IconTimelineEvent,
  IconUserEdit,
  IconUserMinus,
  IconUserPlus,
} from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Donut } from '../charts/Charts';
import { useVizColors } from '../charts/palette';
import { PersonAvatar } from '../people/PersonAvatar';
import { StatStrip } from '../Kpi';

const ICON = { size: 17, stroke: 1.6, 'aria-hidden': true };
const pct = (n, total) => (total ? Math.round((n / total) * 100) : 0);
const fmt = (n) => Number(n ?? 0).toLocaleString('en-US');

/** A solid card with a title, a one-line context and an optional link in its corner. */
function Card({ title, subtitle, action, children, flush = false }) {
  return (
    <section className="hj-wf-card" data-flush={flush || undefined}>
      <header className="hj-wf-card-head">
        <div>
          <h2>{title}</h2>
          {subtitle ? <p>{subtitle}</p> : null}
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}

function CornerLink({ to, children }) {
  return to ? (
    <Link to={to} className="hj-wf-corner">
      {children}
      <IconChevronRight size={14} stroke={1.8} aria-hidden />
    </Link>
  ) : null;
}

/**
 * Parts of a whole as one rounded bar split into segments, with each part named above it: its count, its share and a
 * key in the series colour. "Not recorded" is a grey part at the end, so a half-filled profile is visible as such.
 */
function SplitBar({ label, parts }) {
  const c = useVizColors();
  const total = parts.reduce((s, p) => s + p.count, 0);
  const shown = parts.filter((p) => p.count > 0 || !p.quiet);
  const colour = (p, i) => (p.quiet ? 'var(--hj-fill)' : c.series[i]);
  return (
    <div className="hj-wf-split">
      <div className="hj-wf-split-label">{label}</div>
      <div className="hj-wf-split-figures">
        {shown.map((p) => (
          <div key={p.label} className="hj-wf-split-figure" data-quiet={p.quiet || undefined}>
            <span className="hj-wf-split-name">
              <span className="hj-wf-key" style={{ background: colour(p, parts.indexOf(p)) }} aria-hidden />
              {p.label}
            </span>
            <span className="hj-wf-split-value">
              <b className="num">{fmt(p.count)}</b>
              <span className="num">{pct(p.count, total)}%</span>
            </span>
          </div>
        ))}
      </div>
      <div
        className="hj-wf-bar"
        role="img"
        aria-label={`${label}: ${parts.map((p) => `${p.label} ${p.count} (${pct(p.count, total)}%)`).join(', ')}`}
      >
        {total
          ? parts.map((p, i) =>
              p.count > 0 ? (
                <span
                  key={p.label}
                  title={`${p.label}: ${fmt(p.count)} (${pct(p.count, total)}%)`}
                  style={{ flexGrow: p.count, background: colour(p, i) }}
                />
              ) : null,
            )
          : null}
      </div>
    </div>
  );
}

/** One figure of a two-by-two block: an icon, the number, and what it counts. A number above zero opens its list. */
function Figure({ icon: Icon, label, value, hint, to, tone }) {
  const body = (
    <>
      <span className="hj-wf-figure-label">
        <Icon {...ICON} />
        {label}
      </span>
      <b className="hj-wf-figure-value num" data-tone={value > 0 ? tone : undefined}>
        {fmt(value)}
      </b>
      <span className="hj-wf-figure-hint">{hint}</span>
    </>
  );
  return to && value > 0 ? (
    <Link to={to} className="hj-wf-figure" data-link>
      {body}
    </Link>
  ) : (
    <div className="hj-wf-figure">{body}</div>
  );
}

const REQUEST_ICON = {
  leave: IconBeach,
  overtime: IconClockPlus,
  time: IconFileTime,
  advance: IconCash,
  dataChange: IconUserEdit,
  travelRequest: IconLuggage,
  travelSettlement: IconReceiptRefund,
  expense: IconReceipt,
  letter: IconMail,
  grievance: IconMessageReport,
};
// Where each row's requests are listed (the Approvals list opens one type with ?kind=).
const REQUEST_KIND = {
  leave: 'leave_request',
  overtime: 'ot_request',
  time: 'regularisation_request',
  advance: 'advance',
  dataChange: 'profile_change',
  travelRequest: 'travel_request',
  travelSettlement: 'travel_settlement',
  expense: 'expense_claim',
  letter: 'letter_request',
};

/** A list of kinds with how many of each wait; the count is a filled circle when there are some, a quiet 0 when not. */
function CountList({ rows }) {
  return (
    <ul className="hj-wf-list">
      {rows.map((r) => {
        const Icon = r.icon;
        const inner = (
          <>
            <Icon {...ICON} />
            <span className="hj-wf-list-label">{r.label}</span>
            {r.count > 0 ? <span className="hj-count">{fmt(r.count)}</span> : <span className="hj-wf-zero num">0</span>}
          </>
        );
        return (
          <li key={r.key}>
            {r.to && r.count > 0 ? (
              <Link to={r.to} className="hj-wf-list-row" data-link>
                {inner}
              </Link>
            ) : (
              <div className="hj-wf-list-row">{inner}</div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function whenLabel(p) {
  if (p.daysAway === 0) return 'Today';
  if (p.daysAway === 1) return 'Tomorrow';
  return p.bsLabel ?? p.date;
}

/** Birthdays and work anniversaries: today, tomorrow and the week as three figures, then the people, soonest first. */
function Celebrations({ birthdays, anniversaries, to }) {
  const [tab, setTab] = useState(birthdays.week || !anniversaries.week ? 'birthdays' : 'anniversaries');
  const d = tab === 'birthdays' ? birthdays : anniversaries;
  return (
    <Card title="Celebrations" subtitle="Birthdays and work anniversaries this week" action={<CornerLink to={to}>All events</CornerLink>}>
      <SegmentedControl
        fullWidth
        size="xs"
        radius="md"
        value={tab}
        onChange={setTab}
        data={[
          { value: 'birthdays', label: 'Birthdays' },
          { value: 'anniversaries', label: 'Work anniversaries' },
        ]}
        aria-label="Show birthdays or work anniversaries"
      />
      <div className="hj-wf-when">
        {[
          ['Today', d.today],
          ['Tomorrow', d.tomorrow],
          ['Next 7 days', d.week],
        ].map(([label, n]) => (
          <div key={label}>
            <b className="num">{fmt(n)}</b>
            <span>{label}</span>
          </div>
        ))}
      </div>
      {d.people.length ? (
        <ul className="hj-wf-people">
          {d.people.slice(0, 5).map((p) => (
            <li key={`${p.employeeId}-${p.date}`}>
              <PersonAvatar id={p.employeeId} name={p.name} size={32} />
              <div className="hj-wf-people-who">
                <span>{p.name}</span>
                <small>
                  {tab === 'anniversaries' && p.years ? `${p.years} ${p.years === 1 ? 'year' : 'years'}` : (p.designation ?? '')}
                </small>
              </div>
              <span className="hj-wf-people-when" data-today={p.daysAway === 0 || undefined}>
                {whenLabel(p)}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="hj-wf-empty">{tab === 'birthdays' ? 'No birthdays this week.' : 'No work anniversaries this week.'}</p>
      )}
    </Card>
  );
}

/**
 * The company at a glance, laid out as Rigo's HR dashboard (Overview): the organisation in four numbers, then three
 * columns of cards: who works here (gender, marital status, joiners and leavers), how they are employed and what
 * they celebrate, and what waits for a decision. Every number with records behind it opens them.
 */
export function Workforce({ w, canOpen }) {
  const link = (path) => (canOpen(path.split(/[?#]/)[0]) ? path : undefined);
  const { org, gender, marital, last30, next30 } = w;
  const requests = w.requests.map((r) => ({
    ...r,
    icon: REQUEST_ICON[r.key] ?? IconFileTime,
    to: r.key === 'grievance' ? link('/relations') : REQUEST_KIND[r.key] ? link(`/approvals?kind=${REQUEST_KIND[r.key]}`) : undefined,
  }));
  const waiting = w.requests.reduce((s, r) => s + r.count, 0);
  const net = last30.hires - last30.separated;

  return (
    <div className="hj-wf">
      <StatStrip
        label="Organisation"
        stats={[
          { key: 'employees', label: 'Employees', value: fmt(org.employees), hint: 'active employees on record', to: link('/employees') },
          {
            key: 'branches',
            label: 'Branches',
            value: fmt(org.branches),
            hint: 'branches of the company',
            to: link('/employees/structure'),
          },
          {
            key: 'departments',
            label: 'Departments',
            value: fmt(org.departments),
            hint: 'departments in the structure',
            to: link('/employees/structure'),
          },
          { key: 'units', label: 'Units', value: fmt(org.units), hint: 'business units people work in' },
        ]}
      />

      <div className="hj-wf-grid">
        <div className="hj-wf-col">
          <Card title="People" subtitle="Active employees by gender and marital status">
            <SplitBar
              label="Gender"
              parts={[
                { label: 'Female', count: gender.female },
                { label: 'Male', count: gender.male },
                ...(gender.other ? [{ label: 'Other', count: gender.other }] : []),
                { label: 'Not recorded', count: gender.unknown, quiet: true },
              ]}
            />
            <SplitBar
              label="Marital status"
              parts={[
                { label: 'Single', count: marital.single },
                { label: 'Married', count: marital.married },
                { label: 'Not recorded', count: marital.unknown, quiet: true },
              ]}
            />
          </Card>

          <Card
            title="Joiners and leavers"
            subtitle={
              last30.hires || last30.separated
                ? `Net ${net > 0 ? '+' : net < 0 ? '−' : ''}${fmt(Math.abs(net))} in the last 30 days`
                : 'No one joined or left in the last 30 days'
            }
            flush
          >
            <div className="hj-wf-period">Last 30 days</div>
            <div className="hj-wf-figures">
              <Figure
                icon={IconUserPlus}
                label="New hires"
                value={last30.hires}
                hint="joined in the last 30 days"
                to={link('/employees/onboarding')}
              />
              <Figure
                icon={IconUserMinus}
                label="Separated"
                value={last30.separated}
                hint="left in the last 30 days"
                to={link('/employees/exits')}
              />
            </div>
            <div className="hj-wf-period">Next 30 days</div>
            <div className="hj-wf-figures">
              <Figure
                icon={IconCalendarDue}
                label="Contracts expiring"
                value={next30.contractsExpiring}
                hint="contracts that end within 30 days"
                tone="warn"
                to={link('/employees')}
              />
              <Figure
                icon={IconDoorExit}
                label="Set to separate"
                value={next30.toSeparate}
                hint="last working day within 30 days"
                to={link('/employees/exits')}
              />
            </div>
          </Card>
        </div>

        <div className="hj-wf-col">
          <Card title="Job status" subtitle="How active employees are employed">
            {w.jobStatus.length ? (
              <div className="hj-wf-donut">
                <Donut
                  data={w.jobStatus.map((j) => ({ label: j.label, count: j.count }))}
                  size={176}
                  centerLabel="employees"
                  ariaLabel={`Job status: ${w.jobStatus.map((j) => `${j.label} ${j.count}`).join(', ')}`}
                />
              </div>
            ) : (
              <p className="hj-wf-empty">No active employees yet.</p>
            )}
          </Card>
          <Celebrations birthdays={w.birthdays} anniversaries={w.anniversaries} to={link('/engage')} />
        </div>

        <div className="hj-wf-col">
          <Card
            title="Employee requests"
            subtitle={waiting ? `${fmt(waiting)} waiting for a decision in the company` : 'Nothing is waiting for a decision'}
            action={<CornerLink to={link('/approvals')}>Approvals</CornerLink>}
            flush
          >
            <CountList rows={requests} />
          </Card>
          <Card title="Employee events" subtitle="Changes HR has set in motion" flush>
            <CountList
              rows={[
                { key: 'scheduled', label: 'Scheduled changes', count: w.events.scheduled, icon: IconTimelineEvent },
                {
                  key: 'separation',
                  label: 'Separation requests',
                  count: w.events.separationRequests,
                  icon: IconDoorExit,
                  to: link('/employees/exits'),
                },
              ]}
            />
          </Card>
        </div>
      </div>
    </div>
  );
}
