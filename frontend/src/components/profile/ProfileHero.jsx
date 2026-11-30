import { Skeleton } from '@mantine/core';
import { useId } from 'react';
import { useLocation } from 'react-router-dom';
import { fmtAd } from '../../lib/format';
import { breadcrumbsFor, canOpen } from '../../lib/navigation';
import { rigoBreadcrumbs } from '../../lib/rigoNav';
import { useAccess } from '../../lib/useAccess';
import { Breadcrumbs } from '../PageHeader';
import { StatusBadge } from '../StatusBadge';
import { serviceSpan, tenureWords } from './profileData';
import './profile.css';

/**
 * The trail above a record, as PageHeader draws it: the menu's trail for the address, with `back` ({ to, label })
 * added when the menu does not already lead there and the person can open it.
 */
export function useRecordCrumbs(back) {
  const loc = useLocation();
  const ctx = useAccess();
  const crumbs = [...(rigoBreadcrumbs(loc.pathname, `${loc.search}${loc.hash}`, ctx) ?? breadcrumbsFor(loc.pathname, ctx))];
  if (back && canOpen(back.to, ctx) && !crumbs.some((c) => c.to === back.to)) crumbs.push({ label: back.label, to: back.to });
  return crumbs;
}

/** The facts under the name: status, employee code, when the person joined and how long they have served. */
function heroFacts(e, today) {
  if (!e) return [];
  const span = serviceSpan(e, today);
  const facts = [];
  if (e.status) facts.push({ key: 'status', node: <StatusBadge status={e.status} /> });
  // "Code … · EIN …" as plain text, as Rigo's header has it (CH-5); the EIN is the second employee number.
  if (e.emp_code)
    facts.push({
      key: 'code',
      node: (
        <span>
          Code <span className="num">{e.emp_code}</span>
          {e.alt_code ? (
            <>
              {' · '}EIN <span className="num">{e.alt_code}</span>
            </>
          ) : null}
        </span>
      ),
    });
  if (span.joined && span.phase === 'future') facts.push({ key: 'joins', node: `Joins on ${fmtAd(span.joined)}` });
  else if (span.joined) facts.push({ key: 'joined', node: span.joined === today ? 'Joined today' : `Joined ${fmtAd(span.joined)}` });
  if (span.phase === 'left' && span.exit) facts.push({ key: 'left', node: `Left ${fmtAd(span.exit)}` });
  else if (span.exit && span.exit >= today) facts.push({ key: 'leaves', node: `Last working day ${fmtAd(span.exit)}` });
  const words = span.tenure && span.tenure.days > 0 ? tenureWords(span.tenure) : null;
  if (words) facts.push({ key: 'tenure', node: `${words} of service` });
  return facts;
}

/**
 * The top of a person's page, as a contact card: a large photo or initials, the name in English and in Nepali on one
 * baseline, what they do and where, their status, when they joined and how long they have served, and the page's main
 * actions. On a narrow card it becomes one centred column.
 *
 * - `employee`: the employee row (GET /employees/:id); `name` and `line` stand in for an account with no employee
 *   record (an administrator's My profile).
 * - `order`: 1 when the name is the page's title (HR's employee record), 2 under a hub's title (My profile).
 * - `crumbs`: the trail above the card, when the card is the page's header.
 */
export function ProfileHero({ employee: e, name, line, photo, actions, order = 1, today, crumbs }) {
  const id = useId();
  const Name = order === 1 ? 'h1' : 'h2';
  // Department and where they work: the location when one is set (Rigo's header), else the branch.
  const place = [e?.department_name ?? e?.org_unit_name, e?.work_location || e?.branch_name].filter(Boolean).join(' · ');
  const facts = heroFacts(e, today);
  const card = (
    <div className="hj-pf-hero-frame">
      <div className="hj-pf-hero hj-pf-rise">
        {photo ? <div className="hj-pf-hero-photo">{photo}</div> : null}
        <div className="hj-pf-hero-body">
          <div className="hj-pf-names">
            <Name className="hj-pf-name" id={id}>
              {e?.name_en ?? name}
            </Name>
            {e?.name_ne ? (
              <span className="hj-pf-name-ne" lang="ne">
                {e.name_ne}
              </span>
            ) : null}
          </div>
          {e?.designation ? <p className="hj-pf-role">{e.designation}</p> : null}
          {place ? <p className="hj-pf-place">{place}</p> : null}
          {line ? <p className="hj-pf-place">{line}</p> : null}
          {facts.length ? (
            <div className="hj-pf-facts-clip">
              <ul className="hj-pf-facts" aria-label="Status and service">
                {facts.map((f) => (
                  <li key={f.key}>{f.node}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
        {actions ? <div className="hj-pf-hero-actions">{actions}</div> : null}
      </div>
    </div>
  );
  if (order !== 1) return <section aria-labelledby={id}>{card}</section>;
  return (
    <header className="hj-pf-head">
      <Breadcrumbs items={crumbs} />
      {card}
    </header>
  );
}

/** The hero's shape while the record loads, so the page does not jump when it arrives. */
export function ProfileHeroSkeleton({ crumbs }) {
  return (
    <div className="hj-pf-head" aria-busy="true">
      <Breadcrumbs items={crumbs} />
      <div className="hj-pf-hero-frame">
        <div className="hj-pf-hero">
          <div className="hj-pf-hero-photo">
            <Skeleton circle height={104} />
          </div>
          <div className="hj-pf-hero-body">
            <Skeleton height={30} width="min(320px, 80%)" radius="md" />
            <Skeleton height={16} width="min(200px, 60%)" radius="md" mt={14} />
            <Skeleton height={14} width="min(260px, 70%)" radius="md" mt={10} />
            <Skeleton height={14} width="min(380px, 90%)" radius="md" mt={20} />
          </div>
        </div>
      </div>
    </div>
  );
}
