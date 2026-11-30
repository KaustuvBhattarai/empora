import { SegmentedControl } from '@mantine/core';
import {
  IconBeach,
  IconBuilding,
  IconBuildingCommunity,
  IconCalendarDue,
  IconCash,
  IconClockPlus,
  IconDoorExit,
  IconFileTime,
  IconHierarchy2,
  IconLuggage,
  IconMail,
  IconMessageReport,
  IconPigMoney,
  IconReceipt,
  IconReceiptRefund,
  IconSchool,
  IconTimelineEvent,
  IconUserEdit,
  IconUserMinus,
  IconUserPlus,
  IconUsers,
} from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Donut } from '../charts/Charts';
import { ChartCard } from '../charts/ChartCard';
import { useVizColors } from '../charts/palette';
import { StatTile } from '../overview/StatTile';
import { CornerLink, Tile, TileHead } from '../overview/Tile';
import { PersonAvatar } from '../people/PersonAvatar';
import { CountUp } from '../visual/CountUp';
import {
  MARITAL,
  celebrationsIn,
  contractsEndingPath,
  countShare,
  genderPath,
  jobStatusPath,
  maritalPath,
  movesPath,
  requestPath,
  sharePct,
} from '../../lib/workforceLinks';

const ICON = { size: 16, stroke: 1.7, 'aria-hidden': true };
const pct = (n, total) => (total ? Math.round((n / total) * 100) : 0);
const fmt = (n) => Number(n ?? 0).toLocaleString('en-IN');

/**
 * Parts of a whole as one rounded bar split into segments, with each part named above it: its count, its share and a
 * key in the series colour. "Not recorded" is a grey part at the end, so a half-filled profile is visible as such.
 */
function SplitBar({ label, parts }) {
  const c = useVizColors();
  const total = parts.reduce((s, p) => s + p.count, 0);
  const shown = parts.filter((p) => p.count > 0 || !p.quiet);
  const colour = (p, i) => (p.quiet ? 'var(--hj-fill-strong)' : c.series[i]);
  return (
    <div className="hj-ov-split">
      <div className="hj-ov-split-label">{label}</div>
      <div className="hj-ov-split-figures">
        {shown.map((p) => {
          const inner = (
            <>
              <span className="hj-ov-split-name">
                <span className="hj-ov-swatch" style={{ background: colour(p, parts.indexOf(p)) }} aria-hidden />
                {p.label}
              </span>
              <span className="hj-ov-split-value">
                <b>
                  <CountUp value={p.count} />
                </b>
                <span className="num">({sharePct(p.count, total)}%)</span>
              </span>
            </>
          );
          // A part with people behind it opens them; a zero stays static (CH-21).
          return p.to && p.count > 0 ? (
            <Link key={p.label} to={p.to} className="hj-ov-split-figure" aria-label={`${p.label}: ${countShare(p.count, total)}`}>
              {inner}
            </Link>
          ) : (
            <div key={p.label} className="hj-ov-split-figure" data-quiet={p.quiet || undefined}>
              {inner}
            </div>
          );
        })}
      </div>
      <div
        className="hj-ov-bar"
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
      <span className="hj-ov-figure-label">
        <Icon {...ICON} />
        {label}
      </span>
      <b className="hj-ov-figure-value" data-tone={value > 0 ? tone : undefined}>
        <CountUp value={value} />
      </b>
      <span className="hj-ov-figure-hint">{hint}</span>
    </>
  );
  return to && value > 0 ? (
    <Link to={to} className="hj-ov-figure">
      {body}
    </Link>
  ) : (
    <div className="hj-ov-figure">{body}</div>
  );
}

const REQUEST_ICON = {
  leave: IconBeach,
  allowance: IconCash,
  overtime: IconClockPlus,
  time: IconFileTime,
  advance: IconCash,
  dataChange: IconUserEdit,
  criticalDataChange: IconUserEdit,
  travelRequest: IconLuggage,
  travelSettlement: IconReceiptRefund,
  expense: IconReceipt,
  letter: IconMail,
  additionalSsf: IconPigMoney,
  educationFee: IconSchool,
  grievance: IconMessageReport,
};

/** A list of kinds with how many of each wait; the count is a filled circle when there are some, a quiet 0 when not. */
function CountList({ rows }) {
  return (
    <ul className="hj-ov-list">
      {rows.map((r) => {
        const Icon = r.icon;
        const inner = (
          <>
            <Icon {...ICON} />
            <span className="hj-ov-list-label">{r.label}</span>
            {r.count > 0 ? <span className="hj-count">{fmt(r.count)}</span> : <span className="hj-ov-zero num">0</span>}
          </>
        );
        return (
          <li key={r.key}>
            {r.to && r.count > 0 ? (
              <Link to={r.to} className="hj-ov-list-row">
                {inner}
              </Link>
            ) : (
              <div className="hj-ov-list-row">{inner}</div>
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
  const [when, setWhen] = useState('week');
  const d = tab === 'birthdays' ? birthdays : anniversaries;
  const people = celebrationsIn(d.people, when);
  return (
    <Tile>
      <TileHead
        title="Celebrations"
        subtitle="Birthdays and work anniversaries this week"
        action={<CornerLink to={to}>All events</CornerLink>}
      />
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
      <SegmentedControl
        fullWidth
        size="xs"
        radius="md"
        value={when}
        onChange={setWhen}
        data={[
          { value: 'today', label: `Today ${fmt(d.today)}` },
          { value: 'tomorrow', label: `Tomorrow ${fmt(d.tomorrow)}` },
          { value: 'week', label: `Next 7 days ${fmt(d.week)}` },
          { value: 'all', label: `All ${fmt(d.all ?? d.people.length)}` },
        ]}
        aria-label="When"
      />
      {people.length ? (
        <ul className="hj-ov-people">
          {people.slice(0, 8).map((p) => (
            <li key={`${p.employeeId}-${p.date}`}>
              <PersonAvatar id={p.employeeId} name={p.name} size={32} />
              <div className="hj-ov-people-who">
                <span>{p.name}</span>
                <small>
                  {tab === 'anniversaries' && p.years ? `${p.years} ${p.years === 1 ? 'year' : 'years'}` : (p.designation ?? '')}
                </small>
              </div>
              <span className="hj-ov-people-when" data-today={p.daysAway === 0 || undefined}>
                {whenLabel(p)}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="hj-ov-empty">{tab === 'birthdays' ? 'No birthdays in this period.' : 'No work anniversaries in this period.'}</p>
      )}
    </Tile>
  );
}

/**
 * The company at a glance, as Rigo's HR dashboard shows it (Overview), laid out as tiles of the Overview's grid: the
 * organisation in four numbers, then three columns of cards: who works here (gender, marital status, joiners and
 * leavers), how they are employed and what they celebrate, and what waits for a decision. Every number with records
 * behind it opens them.
 */
export function Workforce({ w, canOpen, group = false }) {
  // The group's figures add up several companies, so they open nothing: each list is one company's.
  const link = (path) => (!group && path && canOpen(path.split(/[?#]/)[0]) ? path : undefined);
  const { org, gender, marital, last30, next30 } = w;
  // A request count shows only to people who may open its list; Rigo's words without a request type stay as a 0.
  const requests = w.requests
    .map((r) => ({ ...r, icon: REQUEST_ICON[r.key] ?? IconFileTime, target: requestPath(r), to: link(requestPath(r)) }))
    .filter((r) => group || !r.target || r.to)
    .filter((r) => r.key !== 'other' || r.count > 0);
  const waiting = requests.reduce((s, r) => s + r.count, 0);
  const net = last30.hires - last30.separated;
  const quarter = { lg: 3, md: 1 };

  return (
    <>
      <div className="hj-ov-grid" data-pairs>
        <StatTile
          icon={IconUsers}
          label="Employees"
          value={org.employees}
          hint="active employees on record"
          to={link('/employees')}
          span={quarter}
        />
        <StatTile
          icon={IconBuilding}
          label="Branches"
          value={org.branches}
          hint="branches of the company"
          to={link('/employees/structure')}
          span={quarter}
        />
        <StatTile
          icon={IconHierarchy2}
          label="Departments"
          value={org.departments}
          hint="departments in the structure"
          to={link('/employees/structure')}
          span={quarter}
        />
        <StatTile
          icon={IconBuildingCommunity}
          label="Units"
          value={org.units}
          hint="units in the company's list"
          to={link('/employees/structure')}
          span={quarter}
        />
      </div>

      <div className="hj-ov-cols">
        <div className="hj-ov-col">
          <Tile>
            <TileHead title="People" subtitle="Active employees by gender and marital status" />
            <SplitBar
              label="Gender"
              parts={[
                { label: 'Female', count: gender.female, to: link(genderPath('female')) },
                { label: 'Male', count: gender.male, to: link(genderPath('male')) },
                ...(gender.other ? [{ label: 'Other', count: gender.other, to: link(genderPath('other')) }] : []),
                { label: 'Not recorded', count: gender.unknown, quiet: true },
              ]}
            />
            <SplitBar
              label="Marital status"
              parts={[
                ...MARITAL.filter(([k]) => k === 'single' || k === 'married' || marital[k]).map(([k, label]) => ({
                  label,
                  count: marital[k] ?? 0,
                  to: link(maritalPath(k)),
                })),
                { label: 'Not recorded', count: marital.unknown, quiet: true },
              ]}
            />
          </Tile>

          <Tile className="hj-ov-flush">
            <TileHead
              title="Joiners and leavers"
              subtitle={
                last30.hires || last30.separated
                  ? `Net ${net > 0 ? '+' : net < 0 ? '−' : ''}${fmt(Math.abs(net))} in the last 30 days`
                  : 'No one joined or left in the last 30 days'
              }
            />
            <div className="hj-ov-period">Last 30 days</div>
            <div className="hj-ov-pair">
              <Figure
                icon={IconUserPlus}
                label="New hires"
                value={last30.hires}
                hint="joined in the last 30 days"
                to={link(movesPath('hires', last30))}
              />
              <Figure
                icon={IconUserMinus}
                label="Separated"
                value={last30.separated}
                hint="left in the last 30 days"
                to={link(movesPath('separated', last30))}
              />
            </div>
            <div className="hj-ov-period">Next 30 days</div>
            <div className="hj-ov-pair">
              <Figure
                icon={IconCalendarDue}
                label="Contracts expiring"
                value={next30.contractsExpiring}
                hint="contracts that end within 30 days"
                tone="warn"
                to={link(contractsEndingPath())}
              />
              <Figure
                icon={IconDoorExit}
                label="Set to separate"
                value={next30.toSeparate}
                hint="last working day within 30 days"
                to={link('/employees/exits')}
              />
            </div>
          </Tile>
        </div>

        <div className="hj-ov-col">
          <div className="hj-ov-chart">
            <ChartCard
              title="Job status"
              subtitle="How active employees are employed"
              table={
                w.jobStatus.length
                  ? {
                      columns: ['Job status', 'Employees', 'Share'],
                      rows: w.jobStatus.map((j) => [j.label, j.count, `${pct(j.count, org.employees)}%`]),
                    }
                  : undefined
              }
            >
              {w.jobStatus.length ? (
                <>
                  <Donut
                    data={w.jobStatus.map((j) => ({ label: j.label, count: j.count }))}
                    size={168}
                    centerLabel="employees"
                    ariaLabel={`Job status: ${w.jobStatus.map((j) => `${j.label} ${j.count}`).join(', ')}`}
                  />
                  {/* Each slice opens its people (CH-21). */}
                  <CountList
                    rows={w.jobStatus.map((j) => ({
                      key: j.key,
                      label: `${j.label} · ${countShare(j.count, org.employees)}`,
                      count: j.count,
                      icon: IconUsers,
                      to: link(jobStatusPath(j)),
                    }))}
                  />
                </>
              ) : (
                <p className="hj-ov-empty">No active employees yet.</p>
              )}
            </ChartCard>
          </div>
          <Celebrations birthdays={w.birthdays} anniversaries={w.anniversaries} to={link('/engage')} />
        </div>

        <div className="hj-ov-col">
          <Tile className="hj-ov-flush">
            <TileHead
              title="Employee requests"
              subtitle={
                waiting
                  ? `${fmt(waiting)} waiting for a decision in the ${group ? 'group' : 'company'}`
                  : 'Nothing is waiting for a decision'
              }
              action={link('/approvals') ? <CornerLink to={link('/approvals')}>Approvals</CornerLink> : null}
            />
            <CountList rows={requests} />
          </Tile>
          <Tile className="hj-ov-flush">
            <TileHead title="Employee events" subtitle="Changes HR has set in motion" />
            <CountList
              rows={[
                { key: 'scheduled', label: 'Employee events', count: w.events.scheduled, icon: IconTimelineEvent },
                {
                  key: 'separation',
                  label: 'Employee set for separation',
                  count: w.events.separationRequests,
                  icon: IconDoorExit,
                  to: link('/employees/exits'),
                },
              ]}
            />
          </Tile>
        </div>
      </div>
    </>
  );
}
