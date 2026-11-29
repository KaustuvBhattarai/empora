import { useId } from 'react';
import './profile.css';

/**
 * Labels and values as a description list, in as many columns as fit. A missing value reads as a dash. A fact marked
 * `wide` (an email address) takes a whole row on a phone rather than breaking mid-word in a narrow column.
 */
export function FactList({ facts }) {
  return (
    <dl className="hj-pf-dl">
      {facts.map((f) => (
        <div key={f.key ?? f.label} data-wide={f.wide || undefined}>
          <dt>{f.label}</dt>
          <dd>{f.value === null || f.value === undefined || f.value === '' ? '—' : f.value}</dd>
        </div>
      ))}
    </dl>
  );
}

/**
 * A card of facts in groups, each with a small heading: `groups` is [{ key, title, facts }]. `children` come after
 * the groups (a note, a button).
 */
export function FactsCard({ title, sub, groups, action, children, className, style }) {
  const titleId = useId();
  return (
    <section className={['hj-pf-card', className].filter(Boolean).join(' ')} style={style} aria-labelledby={titleId}>
      <div className="hj-pf-card-head">
        <div>
          <h2 className="hj-pf-card-title" id={titleId}>
            {title}
          </h2>
          {sub ? <p className="hj-pf-card-sub">{sub}</p> : null}
        </div>
        {action}
      </div>
      {groups
        .filter((g) => g.facts.length)
        .map((g) => (
          <div className="hj-pf-group" key={g.key ?? g.title}>
            {g.title ? <h3 className="hj-pf-group-title">{g.title}</h3> : null}
            <FactList facts={g.facts} />
          </div>
        ))}
      {children}
    </section>
  );
}
