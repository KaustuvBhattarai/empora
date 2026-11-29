import { Collapse, Tooltip } from '@mantine/core';
import { IconChevronDown } from '@tabler/icons-react';
import { useId, useState } from 'react';
import { listOf } from '../../lib/format';
import { PersonAvatar } from '../people/PersonAvatar';
import { datesLabel } from './days';

/**
 * "2 others in your team are off on 14 Mangsir": a dot of the warning colour and the sentence, as a button that shows
 * who and when (a tooltip on hover says the names too). `people` come from teamClash; `viewerId` is shown as "You".
 */
export function TeamClash({ sentence, people, viewerId }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const nameOf = (p) => (p.id === viewerId ? 'You' : p.name);
  return (
    <div className="hj-ap-clash">
      <Tooltip label={listOf(people.map(nameOf), 4)} openDelay={400} disabled={open}>
        <button type="button" className="hj-ap-clash-toggle" aria-expanded={open} aria-controls={id} onClick={() => setOpen((v) => !v)}>
          <span className="hj-dot hj-ap-clash-dot" aria-hidden="true" />
          <span className="hj-ap-clash-text">
            {sentence}{' '}
            <span className="hj-ap-clash-more">
              {open ? 'Hide' : 'Show who'}
              <IconChevronDown size={14} stroke={1.8} className="hj-ap-chev" aria-hidden="true" />
            </span>
          </span>
        </button>
      </Tooltip>
      <Collapse expanded={open} transitionDuration={220} transitionTimingFunction="cubic-bezier(0.22, 1, 0.36, 1)">
        <ul id={id} className="hj-ap-clash-list">
          {people.map((p) => (
            <li key={p.id}>
              <PersonAvatar name={p.name} size={24} />
              <span className="hj-ap-clash-name">{nameOf(p)}</span>
              <span className="hj-ap-clash-when">
                {datesLabel(p.dates)}
                {p.pending ? ', not approved yet' : ''}
              </span>
            </li>
          ))}
        </ul>
      </Collapse>
    </div>
  );
}
