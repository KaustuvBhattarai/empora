import { Anchor } from '@mantine/core';
import { IconArrowNarrowRight, IconPaperclip } from '@tabler/icons-react';
import { leave as leaveApi } from '../../api';
import { HR_ACTION_LABEL, humanize, isHrAction, summaryFields } from '../../lib/approvals';
import { bsMonthLabel, fmtDateShort, fmtMoney, fmtTime, minutesToHm, nptDateOf, plural } from '../../lib/format';
import { clockText, initiatedLabel, lineClock, recordedText } from '../../lib/timeRequests';
import { EXPENSE_TYPE_LABEL, expenseSummary } from '../../pages/expenses/approvalSummary';
import { spanLabel } from './days';

export const TYPE_LABEL = {
  leave_request: 'Leave',
  regularisation_request: 'Attendance correction',
  ot_request: 'Overtime',
  payroll_run: 'Payroll run',
  timesheet: 'Timesheet',
  shift_swap: 'Shift swap',
  letter_request: 'Letter request',
  probation_review: 'Probation',
  resignation: 'Resignation',
  job_requisition: 'Hiring request',
  job_offer: 'Job offer',
  profile_change: 'Profile change',
  training_nomination: 'Training',
  tax_declaration: 'Tax savings',
  donation_entry: 'Donation',
  ssf_additional: 'Additional SSF',
  education_fee: 'Children education fee',
  device_command_request: 'Terminal command',
  attendance_change_request: 'Attendance change',
  head_assignment: 'Head appointment',
  head_completion: 'Head appointment end',
  career_batch: 'Mass event',
  ...HR_ACTION_LABEL,
  ...EXPENSE_TYPE_LABEL,
};

export const typeLabel = (k) => TYPE_LABEL[k] ?? humanize(k);

/** The tag on a card: the request type, except that working from home is named for what it is. */
export const tagOf = (item) => (item.summary?.kind === 'wfh' ? 'Work from home' : typeLabel(item.objectType));

const str = (v) => (v === null || v === undefined ? '' : String(v));
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

/** "17 to 20 Mangsir"; one day once. */
const dateRange = (from, to) => spanLabel(str(from).slice(0, 10), str(to).slice(0, 10)) || fmtDateShort(str(from));

/** An arrow between a value before and after, drawn as an icon (the font's arrow sits low) and read out as "to". */
export function Arrow() {
  return (
    <>
      <IconArrowNarrowRight size={14} stroke={1.6} className="hj-ap-arrow" aria-hidden="true" />
      <span className="hj-visually-hidden"> to </span>
    </>
  );
}

/** "12.0 → 9.0", read out as "12.0 to 9.0". */
function FromTo({ from, to }) {
  return (
    <>
      {from}
      <Arrow />
      {to}
    </>
  );
}

// HR-raised requests list new facts (an event, a date) with no previous value, except a calibration's rating
// (as components/people/ProfileChangeSummary).
const HR_SECTIONS = ['salary', 'career', 'exit', 'disciplinary', 'calibration'];

/** A profile change or an HR action: the section as the title, each field from → to as a change line. */
function profileChange(d, s) {
  const hrSection = HR_SECTIONS.includes(s.section);
  d.title = `${str(s.sectionLabel) || 'Profile'}${s.byHr ? (hrSection ? ' (second HR approval)' : ' (HR edit, second approval)') : ''}`;
  if (s.hasProof) d.facts.push('Proof attached');
  const changes = Array.isArray(s.changes) ? s.changes : [];
  d.changes = changes.slice(0, 4).map((c) => ({
    label: str(c.label),
    from: c.from == null && hrSection ? null : (c.from ?? '(empty)'),
    to: c.to ?? '(cleared)',
  }));
  if (changes.length > 4) d.facts.push(`and ${changes.length - 4} more`);
  if (s.reason) d.quote = str(s.reason);
}

/**
 * A time request (RigoHR's Time Review): each time asked against what the device recorded that day, as from → to lines
 * ("Check-in: 09:12 → 09:00"), and the day's recorded punches in words under them (SS-17). Days past the fourth are
 * counted, not listed.
 */
function timeRequest(d, s) {
  const lines = Array.isArray(s.lines) ? s.lines : [];
  const recorded = Object.fromEntries((Array.isArray(s.recorded) ? s.recorded : []).map((r) => [r.localDate, r]));
  const several = lines.length > 1;
  d.title = 'Time request';
  d.when = dateRange(s.local_date, s.to_date ?? s.local_date);
  if (several) d.amount = `${lines.length} days`;
  const shown = lines.slice(0, 4);
  for (const l of shown) {
    const day = recorded[l.localDate];
    const prefix = several ? `${fmtDateShort(l.localDate)} ` : '';
    if (l.inTime)
      d.changes.push({
        label: `${prefix}${several ? 'check-in' : 'Check-in'}`,
        from: day?.firstIn ? clockText(day.firstIn) : 'none',
        to: lineClock(l, 'in'),
      });
    if (l.outTime)
      d.changes.push({
        label: `${prefix}${several ? 'check-out' : 'Check-out'}`,
        from: day?.lastOut ? clockText(day.lastOut, nptDateOf(day.lastOut) > l.localDate) : 'none',
        to: lineClock(l, 'out'),
      });
    if (day) d.recorded.push(`${several ? `${fmtDateShort(l.localDate)}: ` : ''}${recordedText(day)}`);
  }
  if (lines.length > 4) d.facts.push(`and ${lines.length - 4} more ${lines.length - 4 === 1 ? 'day' : 'days'}`);
  if (s.initiatedBy && s.initiatedBy !== 'self')
    d.facts.push(`Filed by ${str(s.filedBy) || initiatedLabel(s.initiatedBy).toLowerCase()} for them`);
  if (s.reason) d.quote = str(s.reason);
}

/**
 * What a request asks, in the parts a card lays out: `title` (what is asked, in a few words), `when` (its days or
 * time) and `amount` (how much: days, hours, money), `facts` (quiet details), `changes` (from → to lines), `quote`
 * (the person's own words) and `quotes` (someone else's, with their name), `notes` (what to look at before deciding,
 * marked like a warning) and `links`. Never raw JSON or ids.
 */
export function describe(item) {
  const s = item.summary ?? {};
  const d = { title: null, when: null, amount: null, facts: [], changes: [], recorded: [], quote: null, quotes: [], notes: [], links: [] };
  switch (item.objectType) {
    case 'leave_request': {
      const days = Number(s.days);
      d.title = str(s.leaveTypeName ?? s.leaveType) || 'Leave';
      if (s.kind === 'add') {
        // A claim for compensatory leave earned on the days worked: the days are added once it is approved.
        d.title = `${d.title}: add for days worked`;
        d.when = `${dateRange(s.from, s.to)}${s.halfDay ? ', half day' : ''}`;
        d.amount = `+${str(s.days)} ${days === 1 ? 'day' : 'days'}`;
      } else if (s.fromTime) {
        d.when = `${dateRange(s.from, s.to)}, ${str(s.fromTime)}–${str(s.toTime)}`;
        d.amount = `${str(s.hours)} h, ${str(s.days)} of a day`;
      } else {
        d.when = `${dateRange(s.from, s.to)}${s.halfDay ? ', half day' : ''}`;
        d.amount = `${str(s.days)} ${days === 1 ? 'day' : 'days'}`;
      }
      d.facts.push(
        <span key="bal">
          Balance <FromTo from={Number(s.balanceNow ?? 0).toFixed(1)} to={Number(s.balanceAfter ?? 0).toFixed(1)} />
        </span>,
      );
      if (s.reason) d.quote = str(s.reason);
      if (s.hasAttachment)
        d.links.push(
          <Anchor key="att" href={leaveApi.attachmentUrl(item.objectId)} target="_blank" rel="noopener" className="hj-ap-link">
            <IconPaperclip size={14} stroke={1.7} aria-hidden />
            Open the attached certificate
          </Anchor>,
        );
      // Who else is off is the card's team clash (GET /leave/team-calendar); `teamOverlap` stands in when that fails.
      break;
    }
    case 'regularisation_request': {
      if (s.kind === 'missed_punch' && Array.isArray(s.lines) && s.lines.length) {
        timeRequest(d, s);
        break;
      }
      const KIND = {
        wfh: 'Working from home',
        missed_punch: 'Missed punch',
        on_duty: 'On duty elsewhere',
        half_day: 'Half day',
        shift_change: 'Shift change',
      };
      const kind = KIND[str(s.kind)] ?? str(s.kind).replace(/_/g, ' ');
      d.title = cap(kind || 'Attendance correction');
      d.when = `${fmtDateShort(str(s.local_date))}${
        s.punch_time ? `, ${str(s.punch_direction).toLowerCase() === 'in' ? 'clock-in' : 'clock-out'} at ${fmtTime(str(s.punch_time))}` : ''
      }`;
      if (s.reason) d.quote = str(s.reason);
      if (s.over_limit) d.notes.push('Over the remote work limit');
      break;
    }
    case 'ot_request':
      d.title = `${minutesToHm(Number(s.requested_min))} overtime`;
      d.when = fmtDateShort(str(s.local_date));
      if (s.reason) d.quote = str(s.reason);
      break;
    case 'payroll_run':
      d.title = `${cap(str(s.run_type))} run for ${bsMonthLabel(Number(s.bs_year), Number(s.bs_month))}`;
      d.amount = `Net ${fmtMoney(str(s.total_net))}`;
      d.facts.push(`${str(s.payslips)} payslips`);
      break;
    case 'timesheet':
      d.title = `${minutesToHm(Number(s.totalMin))} logged`;
      d.when = dateRange(s.weekStart, s.weekEnd);
      d.facts.push(`Attended ${minutesToHm(Number(s.attendanceMin ?? 0))}`);
      if (Array.isArray(s.projects) && s.projects.length) d.facts.push(s.projects.map((x) => `${x.name} ${minutesToHm(x.min)}`).join(', '));
      if (s.note) d.quote = str(s.note);
      break;
    case 'shift_swap':
      d.title = `Swap shifts with ${str(s.colleague_name)}`;
      d.when = `${fmtDateShort(str(s.local_date))}, ${str(s.requester_shift_code ?? 'Off')} ⇄ ${str(s.colleague_shift_code ?? 'Off')}`;
      if (s.reason) d.quote = str(s.reason);
      if (s.colleague_note) d.quotes.push({ by: str(s.colleague_name), text: str(s.colleague_note) });
      break;
    case 'letter_request':
      d.title = `${str(s.letter ?? 'Letter')} requested`;
      if (s.purpose) d.facts.push(`For ${str(s.purpose)}`);
      if (s.addressed_to) d.facts.push(`To ${str(s.addressed_to)}`);
      break;
    case 'job_requisition':
      d.title = `Hire ${str(s.headcount ?? 1)} × ${str(s.title ?? '')}${s.department ? ` for ${str(s.department)}` : ''}`;
      if (s.salary_min || s.salary_max)
        d.facts.push(
          `Budget NPR ${[s.salary_min, s.salary_max]
            .filter(Boolean)
            .map((x) => fmtMoney(str(x), { decimals: 0, currency: false }))
            .join('–')} a month`,
        );
      if (s.justification) d.quote = str(s.justification);
      break;
    case 'job_offer':
      d.title = `Offer to ${str(s.candidate ?? '')} as ${str(s.designation ?? '')}`;
      d.amount = `${fmtMoney(str(s.salary ?? 0))} a month`;
      d.facts.push(`Joins ${fmtDateShort(str(s.join_date))}`);
      break;
    case 'profile_change':
      profileChange(d, s);
      break;
    case 'training_nomination':
      d.title = `Join ${str(s.course_title)}`;
      if (s.starts_at) d.when = fmtDateShort(str(s.starts_at).slice(0, 10));
      if (Number(s.cost) > 0) d.facts.push(`Cost ${fmtMoney(str(s.cost))}`);
      if (s.reason) d.quote = str(s.reason);
      break;
    case 'tax_declaration': {
      const fy = Number(s.fiscalYearStart);
      const parts = [
        ['Life insurance', s.lifePremium],
        ['Health insurance', s.healthPremium],
        ['CIT a month', s.citMonthly],
        ['Other retirement', s.otherRetirementAnnual],
        ['Medical', s.medicalCost],
        ['Donations', s.donation],
      ];
      d.title = `Tax savings for FY ${fy}/${String(fy + 1).slice(-2)}`;
      d.when =
        parts
          .filter(([, v]) => Number(v) > 0)
          .map(([k, v]) => `${k} ${fmtMoney(str(v))}`)
          .join(', ') || 'Nothing declared';
      d.facts.push(plural(Number(s.proofs ?? 0), 'proof file'));
      d.facts.push('Check the receipts under Payroll, Tax declarations');
      if (s.note) d.quote = str(s.note);
      break;
    }
    case 'donation_entry': {
      // An employee's donation for their tax (PP-20).
      const fy = Number(s.fiscalYearStart);
      d.title = `Donation to ${str(s.institution)}`;
      d.when = fmtDateShort(s.date);
      d.amount = fmtMoney(str(s.amount));
      d.facts.push(`${str(s.kindLabel)}, FY ${fy}/${String(fy + 1).slice(-2)}`);
      if (s.receipt) d.facts.push('Receipt attached');
      else d.notes.push('No receipt attached.');
      if (s.note) d.quote = str(s.note);
      break;
    }
    case 'ssf_additional':
      // Additional SSF on top of the 11% (PP-3): an approval starts the amount from the month asked for.
      d.title = Number(s.amount) > 0 ? `Additional SSF from ${str(s.from)}` : `Stop additional SSF from ${str(s.from)}`;
      if (Number(s.amount) > 0) d.amount = `${fmtMoney(str(s.amount))} a month`;
      d.facts.push(`Now ${fmtMoney(str(s.current ?? 0))} a month`);
      if (s.note) d.quote = str(s.note);
      break;
    case 'education_fee':
      // Children's education fee (PP-4): an approved entry counts for the tax deduction from the next pay run.
      d.title = `Education fee for ${str(s.child)}${s.relation ? ` (${s.relation === 'son' ? 'son' : 'daughter'})` : ''}`;
      d.amount = fmtMoney(str(s.paid ?? 0));
      d.facts.push(`FY ${str(s.fy)}`, `${str(s.payments)} payment(s)`, `${str(s.proofs)} receipt(s)`);
      if (s.note) d.quote = str(s.note);
      break;
    case 'device_command_request':
      // CLEAR LOG deletes every punch stored on the terminal; a second person approves it (SEC-B-20).
      d.title = `${str(s.command)} on ${str(s.deviceName ?? s.serialNo)}${s.deviceName ? ` (${str(s.serialNo)})` : ''}`;
      d.facts.push(`Asked by ${str(s.requestedBy)}`);
      if (s.reason) d.quote = str(s.reason);
      d.notes.push('Deletes every punch stored on the terminal. Approve only if they have all reached Empora.');
      break;
    case 'attendance_change_request': {
      // Hand-entered attendance past the day's limits waits for a second person (empora/attendance_tools/second_approval.py).
      const over = { rows: `${s.limits?.rows} rows`, employees: `${s.limits?.employees} people`, days: `${s.limits?.days} dates` };
      if (s.kind === 'manual_punch') {
        d.title = `Manual ${str(s.direction).toLowerCase() === 'in' ? 'clock-in' : 'clock-out'} for ${str(s.employeeName ?? 'an employee')}`;
        d.when = `${fmtDateShort(s.localDate)} at ${str(s.time ?? '')}`;
      } else if (s.kind === 'void_punch') {
        // Removing a wrong punch (AT-24, RigoHR's Delete attendance).
        d.title = `Remove a ${str(s.direction).toLowerCase() === 'in' ? 'clock-in' : 'clock-out'} for ${str(s.employeeName ?? 'an employee')}`;
        d.when = `${fmtDateShort(s.localDate)} at ${str(s.time ?? '')}`;
      } else if (s.kind === 'time_request') {
        // HR's Assign Time past the day's limits: each day's times as entered.
        d.title = `Assigned time for ${str(s.employeeName ?? 'an employee')}`;
        d.when = dateRange(s.from, s.to);
        const lines = Array.isArray(s.lines) ? s.lines : [];
        d.changes = lines.slice(0, 4).map((l) => ({
          label: fmtDateShort(l.localDate),
          from: null,
          to: [l.inTime && `in ${l.inTime}`, l.outTime && `out ${l.outTime}${l.outNextDay ? ' (next day)' : ''}`]
            .filter(Boolean)
            .join(', '),
        }));
        if (lines.length > 4) d.facts.push(`and ${lines.length - 4} more`);
      } else d.title = `Attendance upload${s.filename ? ` ${str(s.filename)}` : ''}`;
      d.facts.push(
        `${Number(s.rows ?? 0)} rows, ${Number(s.employees ?? 0)} people, ${Number(s.days ?? 0)} dates, entered by ${str(s.requestedBy ?? 'HR')}`,
      );
      if (Array.isArray(s.over) && s.over.length) d.notes.push(`Over the day’s limit of ${s.over.map((k) => over[k] ?? k).join(' and ')}`);
      if (s.reason) d.quote = str(s.reason);
      break;
    }
    case 'probation_review':
    case 'resignation':
      // The lifecycle module words these itself (empora/lifecycle/api.py probation_summary, resignation_summary).
      d.title = str(s.headline ?? typeLabel(item.objectType));
      if (s.detail) d.facts.push(str(s.detail));
      if (s.note) d.quote = str(s.note);
      break;
    default: {
      // HR actions waiting for a second HR user carry the same from/to lines as a profile change.
      if (isHrAction(item.objectType)) {
        profileChange(d, s);
        break;
      }
      const x = expenseSummary(item.objectType, item.objectId, s);
      if (x) {
        d.title = x.main;
        d.facts.push(...x.extra);
        break;
      }
      // A request type this page has no words for yet: its headline when the module gives one, else its plain fields
      // in words (never raw JSON or ids).
      if (s?.headline) {
        d.title = str(s.headline);
        if (s.detail) d.facts.push(str(s.detail));
        break;
      }
      const fields = summaryFields(s, { fmtDate: fmtDateShort });
      if (fields.length) d.title = fields.map(([k, v]) => `${k}: ${v}`).join(' · ');
      else d.facts.push('Open Details to see the request.');
    }
  }
  // Filed for the person by someone else: their manager, HR or a named proxy (CH-15, CH-16).
  // A correction card says who filed it itself (initiatedBy, above), and its filedBy is set for one's own requests too.
  const ownFiler = item.objectType === 'regularisation_request' && s.initiatedBy;
  if (s.filedBy && !ownFiler && ['leave_request', 'regularisation_request', 'ot_request'].includes(item.objectType))
    d.facts.push(`Filed by ${str(s.filedBy)}`);
  return d;
}

/** The request in one plain line, for a confirmation: "Leave, 17 to 20 Mangsir". */
export function oneLine(item) {
  const d = describe(item);
  const what = typeof d.title === 'string' && d.title ? d.title : tagOf(item);
  return d.when ? `${what}, ${d.when}` : what;
}
