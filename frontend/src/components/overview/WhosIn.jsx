import { Avatar, Tooltip } from '@mantine/core';
import { fmtTime, plural } from '../../lib/format';
import { PersonAvatar } from '../people/PersonAvatar';
import { CountUp } from '../visual/CountUp';
import { Go, Tile, TileHead } from './Tile';

const FACES = 8;

/**
 * Who's in: the faces of the people who have clocked in today, the latest first, overlapping in a row, with how many
 * more there are. The whole tile opens the full list. Before anyone is in it says when the first shift starts.
 *
 * marks: the dashboard's arrivals [{employeeId, name, at}], earliest first.
 */
export function WhosIn({ marks, to, firstStart, span }) {
  const latest = [...marks].reverse();
  const faces = latest.slice(0, FACES);
  const more = marks.length - faces.length;
  if (!marks.length)
    return (
      <Tile span={span}>
        <TileHead title="Who's in" subtitle="People who have clocked in today" />
        <div className="hj-ov-placeholder-faces" aria-hidden>
          {Array.from({ length: 5 }, (_, i) => (
            <span key={i} />
          ))}
        </div>
        <p className="hj-ov-empty">No one has clocked in yet today.{firstStart ? ` The first shift starts at ${firstStart}.` : ''}</p>
      </Tile>
    );
  return (
    <Tile span={span} to={to}>
      <TileHead title="Who's in" subtitle={`Latest clock-in at ${fmtTime(latest[0].at)}`} />
      <div className="hj-ov-in-figure">
        <b>
          <CountUp value={marks.length} />
        </b>
        <span>{marks.length === 1 ? 'person has clocked in' : 'people have clocked in'}</span>
      </div>
      <div className="hj-ov-faces">
        <Tooltip.Group openDelay={200} closeDelay={80}>
          {/* The faces are a picture of the list the tile opens; their initials would only clutter its name. */}
          <Avatar.Group spacing={10} aria-hidden>
            {faces.map((m) => (
              <Tooltip key={m.employeeId} label={`${m.name}, ${fmtTime(m.at)}`}>
                <PersonAvatar id={m.employeeId} name={m.name} size={36} />
              </Tooltip>
            ))}
          </Avatar.Group>
        </Tooltip.Group>
        {more > 0 ? <span className="hj-ov-more">+{plural(more, 'more', 'more')}</span> : null}
      </div>
      {to ? <Go /> : null}
    </Tile>
  );
}
