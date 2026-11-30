import { Anchor, Badge, Button, Group } from '@mantine/core';
import { IconCheck, IconRoute, IconUserShield, IconX } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { fmtDateShort, fmtTime, listOf, relativeTime } from '../../lib/format';
import { NepaliName } from '../NepaliName';
import { PersonAvatar } from '../people/PersonAvatar';
import { Arrow, describe, tagOf } from './describe';
import { MiniCalendar } from './MiniCalendar';
import { TeamClash } from './TeamClash';
import { useSwipe } from './useSwipe';
import './approvals.css';

/** Quiet items in a row with a dot between them; a dot never starts a line (approvals.css .hj-ap-dots). */
function Dotted({ items, className }) {
  return (
    <div className={`hj-ap-dots ${className}`}>
      <div className="hj-ap-dots-in">
        {items.map((x, i) => (
          <span key={i} className="hj-ap-dot-item">
            {x}
          </span>
        ))}
      </div>
    </div>
  );
}

/**
 * One request in the inbox: who asks (photo or initials, name, designation and department), what they ask (the type as
 * a neutral tag, the days, how much, their reason), the days on a small calendar, who else in the team is off then,
 * and the decision. The card is the keyboard queue's stop (the page's J, K, A, R and Enter act on it) and, on a touch
 * screen, can be swiped: right asks to approve, left to reject, and the page confirms before anything is sent.
 *
 * The card's root is a Mantine Group: the browser tests find a request as the group holding its type, its time and
 * its Approve button (server/tests/e2e/test_actions.py).
 */
export function ApprovalCard({
  item,
  tabbable,
  busy,
  leaving,
  person,
  days,
  offMap,
  clash,
  alsoOff,
  viewerId,
  profileHref,
  onFocus,
  onKeyDown,
  onApprove,
  onReject,
  onDetails,
  onSwipe,
}) {
  const swipe = useSwipe(onSwipe, { enabled: !busy && !leaving });
  const d = describe(item);
  const name = item.employee?.nameEn ?? 'Unknown employee';
  const tag = tagOf(item);
  const role = person ? [person.designation, person.unit_name].filter(Boolean).join(', ') : '';
  const deciding = busy === item.instanceId;
  const locked = busy === 'bulk' || !!leaving;
  return (
    <div className="hj-ap-item" data-leaving={leaving || undefined}>
      <div className="hj-ap-swipe">
        <div className="hj-ap-reveal" aria-hidden="true">
          <span className="hj-ap-reveal-approve">
            <IconCheck size={20} stroke={2} />
            Approve
          </span>
          <span className="hj-ap-reveal-reject">
            Reject
            <IconX size={20} stroke={2} />
          </span>
        </div>
        <Group
          gap={0}
          align="stretch"
          wrap="wrap"
          className="hj-ap-card"
          role="listitem"
          data-approval
          data-id={item.instanceId}
          tabIndex={tabbable ? 0 : -1}
          aria-label={`${name}, ${tag.toLowerCase()}, sent ${relativeTime(item.createdAt)}`}
          aria-describedby="approvals-keys"
          aria-keyshortcuts="J K A R Enter"
          onFocus={onFocus}
          onKeyDown={onKeyDown}
          {...swipe}
        >
          <div className="hj-ap-head">
            <PersonAvatar id={item.employee?.id} name={name} hasAvatar={person?.has_avatar} size={40} />
            <div className="hj-ap-who">
              <div className="hj-ap-name-row">
                {profileHref ? (
                  <Anchor component={Link} to={profileHref} className="hj-ap-name" c="inherit">
                    {name}
                  </Anchor>
                ) : (
                  <span className="hj-ap-name">{name}</span>
                )}
                <NepaliName>{item.employee?.nameNe}</NepaliName>
              </div>
              <Dotted className="hj-ap-role" items={[role, item.employee?.empCode].filter(Boolean)} />
            </div>
            <span className="hj-ap-sent" title={`Sent ${fmtDateShort(item.createdAt)} at ${fmtTime(item.createdAt)}`}>
              {relativeTime(item.createdAt)}
            </span>
          </div>

          <div className="hj-ap-body" data-calendar={days ? '' : undefined}>
            <div className="hj-ap-ask">
              <div className="hj-ap-kicker">
                <Badge color="gray" size="sm">
                  {tag}
                </Badge>
              </div>
              {d.title ? <div className="hj-ap-title">{d.title}</div> : null}
              {d.when || d.amount ? <Dotted className="hj-ap-line" items={[d.when, d.amount].filter(Boolean)} /> : null}
              {d.changes.length ? (
                <ul className="hj-ap-changes">
                  {d.changes.map((c, i) => (
                    <li key={i}>
                      <span className="hj-ap-change-label">{c.label}</span>{' '}
                      {c.from !== null ? (
                        <>
                          <span className="hj-ap-change-from">{c.from}</span>
                          <Arrow />
                        </>
                      ) : null}
                      <span className="hj-ap-change-to">{c.to}</span>
                    </li>
                  ))}
                </ul>
              ) : null}
              {d.recorded.length ? (
                <ul className="hj-ap-recorded" aria-label="Recorded by the device">
                  {d.recorded.map((r, i) => (
                    <li key={i}>
                      <span className="hj-ap-change-label">Recorded</span> {r}
                    </li>
                  ))}
                </ul>
              ) : null}
              {d.facts.length ? <Dotted className="hj-ap-facts" items={d.facts} /> : null}
              {d.quote ? <blockquote className="hj-ap-quote">{d.quote}</blockquote> : null}
              {d.quotes.map((q) => (
                <blockquote key={q.by} className="hj-ap-quote">
                  <span className="hj-ap-quote-by">{q.by}:</span> {q.text}
                </blockquote>
              ))}
              {d.links.length ? <div className="hj-ap-links">{d.links}</div> : null}
              {d.notes.map((n, i) => (
                <p key={i} className="hj-ap-note">
                  {n}
                </p>
              ))}
              {clash ? (
                <TeamClash sentence={clash.sentence} people={clash.people} viewerId={viewerId} />
              ) : alsoOff?.length ? (
                <p className="hj-ap-note">Also off then: {listOf(alsoOff, 4)}</p>
              ) : null}
            </div>
            {days ? <MiniCalendar from={days.from} to={days.to} offMap={offMap} clashDates={clash?.dates ?? []} /> : null}
          </div>

          <div className="hj-ap-foot">
            <div className="hj-ap-foot-notes">
              {item.totalSteps > 1 ? (
                <span className="hj-note">
                  Step {item.step + 1} of {item.totalSteps}
                </span>
              ) : null}
              {item.override ? (
                <span className="hj-note" title="You would decide instead of the approver for this step; a reason is required.">
                  <IconUserShield size={14} stroke={1.7} aria-hidden />
                  Deciding for {item.stepLabel ?? 'the approver'}
                </span>
              ) : null}
              {/* Why the request came to this person (an absent approver, an escalation). */}
              {(item.routing ?? []).map((n, i) => (
                <span key={i} className="hj-note hj-ap-route">
                  <IconRoute size={14} stroke={1.7} aria-hidden />
                  {String(n)}
                </span>
              ))}
            </div>
            <div className="hj-ap-actions">
              <Button variant="subtle" color="gray" className="hj-ap-details" onClick={onDetails}>
                Details
              </Button>
              <Button variant="default" leftSection={<IconX size={16} stroke={1.8} />} disabled={deciding || locked} onClick={onReject}>
                Reject
              </Button>
              <Button leftSection={<IconCheck size={16} stroke={1.8} />} loading={deciding} disabled={locked} onClick={onApprove}>
                Approve
              </Button>
            </div>
          </div>
        </Group>
      </div>
    </div>
  );
}
