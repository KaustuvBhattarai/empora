import { Button, Skeleton, Text } from '@mantine/core';
import {
  IconArrowsExchange,
  IconBriefcase,
  IconCalendarPause,
  IconCash,
  IconCircleCheck,
  IconDoorExit,
  IconHierarchy2,
  IconHourglass,
  IconId,
  IconNote,
  IconPlayerPause,
  IconPlus,
  IconStairsUp,
  IconTrendingUp,
  IconUserPlus,
} from '@tabler/icons-react';
import { Fragment, useEffect, useId, useState } from 'react';
import { people } from '../../api/people';
import { fmtAd } from '../../lib/format';
import { toast } from '../../lib/toast';
import { StatusPill } from '../StatusBadge';
import { CareerRecorder } from './CareerRecorder';
import { buildCareer, groupByYear } from './profileData';
import './profile.css';

const ICON = { size: 16, stroke: 1.7 };
const KIND_ICON = {
  hire: IconUserPlus,
  rehire: IconUserPlus,
  confirmation: IconCircleCheck,
  probation_end: IconHourglass,
  promotion: IconTrendingUp,
  transfer: IconArrowsExchange,
  placement: IconArrowsExchange,
  deputation: IconArrowsExchange,
  designation_change: IconId,
  grade_change: IconStairsUp,
  manager_change: IconHierarchy2,
  employment_type_change: IconBriefcase,
  level_change: IconStairsUp,
  functional_title_change: IconId,
  status_change: IconBriefcase,
  unit_transfer: IconArrowsExchange,
  location_transfer: IconArrowsExchange,
  acting: IconBriefcase,
  salary_revision: IconCash,
  suspension: IconPlayerPause,
  leave_of_absence: IconCalendarPause,
  separation: IconDoorExit,
  note: IconNote,
};

function Step({ s, canCancel, onCancel }) {
  const Icon = KIND_ICON[s.kind] ?? IconBriefcase;
  const ahead = s.state !== 'done';
  return (
    <li className="hj-pf-step" data-current={s.current || undefined} data-ahead={ahead || undefined}>
      <span className="hj-pf-mark" aria-hidden="true">
        <Icon {...ICON} />
      </span>
      <div className="hj-pf-step-body">
        <div className="hj-pf-step-head">
          <p className="hj-pf-step-title">
            <span>{s.label}</span>
            {s.state === 'scheduled' ? <StatusPill tone="info">Scheduled</StatusPill> : null}
            {s.state === 'upcoming' ? <StatusPill tone="neutral">Upcoming</StatusPill> : null}
          </p>
          {s.date ? (
            <time className="hj-pf-step-date" dateTime={s.date}>
              {fmtAd(s.date)}
            </time>
          ) : null}
        </div>
        {s.summary ? <p className="hj-pf-step-text">{s.summary}</p> : null}
        {s.reason ? <p className="hj-pf-step-quiet">Reason: {s.reason}</p> : null}
        {s.note ? <p className="hj-pf-step-quiet">“{s.note}”</p> : null}
        {s.by ? <p className="hj-pf-step-quiet">Recorded by {s.by}</p> : null}
        {canCancel && s.state === 'scheduled' && s.eventId ? (
          <Button size="compact-sm" variant="subtle" color="red" mt={6} ml={-8} onClick={() => onCancel(s.eventId)}>
            Cancel this change
          </Button>
        ) : null}
      </div>
    </li>
  );
}

/**
 * The career as a story, newest first, on a rail: what is scheduled or ahead (dashed), then each step that happened,
 * the latest marked in the accent. Steps come from the career events, the employee record (join date, probation end,
 * exit date) and the assignment history (profileData.buildCareer), so a person with only a join date shows just that.
 * Grouped by year when it spans more than one.
 *
 * - `limit`: show the newest steps only; `action` at the head (e.g. a link to the whole history). Without an action, a
 *   longer story gets a "Show all" button instead.
 * - `canEdit` (HR): a "Record a change" button, and cancelling a scheduled change. `startWith` opens the recorder on a
 *   kind (the edit form's "Record a job change"); `onStarted` clears it. `onChanged` runs after a change is saved.
 */
export function CareerStory({
  employeeId,
  employee,
  events,
  assignments,
  loading,
  error,
  today,
  limit,
  title = 'Career',
  action,
  canEdit = false,
  onChanged,
  onRecorded,
  startWith,
  onStarted,
  className,
  style,
}) {
  const titleId = useId();
  const [recording, setRecording] = useState(null);
  const [expanded, setExpanded] = useState(false);
  useEffect(() => {
    if (!startWith || !canEdit) return;
    setRecording(startWith);
    onStarted?.();
  }, [startWith, canEdit]); // eslint-disable-line react-hooks/exhaustive-deps

  const steps = buildCareer({ events, assignments, employee, today });
  const cut = limit && !expanded && steps.length > limit;
  const shown = cut ? steps.slice(0, limit) : steps;
  const groups = groupByYear(shown);
  const grouped = groups.length > 1;
  const onlyJoined = steps.length === 1 && steps[0].kind === 'hire' && !events?.length;

  const cancel = async (id) => {
    try {
      await people.cancelCareer(employeeId, id);
      toast.ok('Scheduled change cancelled.');
      onChanged?.();
    } catch (e) {
      toast.err(e);
    }
  };

  const head = canEdit ? (
    <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setRecording('promotion')}>
      Record a change
    </Button>
  ) : (
    action
  );
  return (
    <section className={['hj-pf-card', className].filter(Boolean).join(' ')} style={style} aria-labelledby={titleId}>
      <div className="hj-pf-card-head">
        <div>
          <h2 className="hj-pf-card-title" id={titleId}>
            {title}
          </h2>
          {steps.length > 1 ? (
            <p className="hj-pf-card-sub">{cut ? `The latest ${shown.length} of ${steps.length} steps` : `${steps.length} steps`}</p>
          ) : null}
        </div>
        {head}
      </div>
      {error ? (
        <Text size="sm" c="dimmed">
          {error}
        </Text>
      ) : loading && !events ? (
        <div aria-hidden="true">
          {[0, 1].map((i) => (
            <div key={i} style={{ display: 'flex', gap: 16, marginBottom: 20 }}>
              <Skeleton circle height={32} />
              <div style={{ flex: 1 }}>
                <Skeleton height={14} width="40%" radius="md" mt={4} />
                <Skeleton height={12} width="65%" radius="md" mt={10} />
              </div>
            </div>
          ))}
        </div>
      ) : steps.length ? (
        <div className="hj-pf-story">
          {groups.map((g) => (
            <Fragment key={g.year}>
              {grouped ? <h3 className="hj-pf-year">{g.year}</h3> : null}
              <ol>
                {g.steps.map((s) => (
                  <Step key={s.key} s={s} canCancel={canEdit} onCancel={cancel} />
                ))}
              </ol>
            </Fragment>
          ))}
        </div>
      ) : (
        <Text size="sm" c="dimmed">
          No career events yet. Promotions, transfers and confirmations appear here.
        </Text>
      )}
      {cut && !action ? (
        <Button variant="subtle" size="compact-sm" mt="md" ml={-8} onClick={() => setExpanded(true)}>
          {`Show all ${steps.length} steps`}
        </Button>
      ) : null}
      {onlyJoined ? <p className="hj-pf-story-foot">Promotions, transfers and confirmations appear here as they are recorded.</p> : null}
      {canEdit ? (
        <CareerRecorder
          employeeId={employeeId}
          kind={recording}
          onClose={() => setRecording(null)}
          onSaved={(r) => {
            setRecording(null);
            onChanged?.();
            onRecorded?.(r);
          }}
        />
      ) : null}
    </section>
  );
}
