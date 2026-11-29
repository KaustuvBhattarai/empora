import { Anchor } from '@mantine/core';
import { IconAlertTriangle, IconCheck, IconClockHour4, IconFingerprint, IconInbox } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { attentionTarget } from '../../lib/attention';
import { Tile, TileHead } from './Tile';

// Icons for the "Needs attention" kinds; where each one is dealt with is lib/attention.js.
const ATTENTION_ICON = {
  device_offline: IconFingerprint,
  unmapped_punches: IconFingerprint,
  ot_unapproved: IconClockHour4,
  leave_overdue: IconInbox,
};

/** What needs attention (a terminal offline, punches from unknown PINs, overtime or leave waiting), each with its fix. */
export function AttentionTile({ items, canOpen, span }) {
  return (
    <Tile span={span}>
      <TileHead
        title={
          <>
            Needs attention <span className="hj-count">{items.length}</span>
          </>
        }
      />
      <ul className="hj-ov-alerts">
        {items.map((n, i) => {
          const a = attentionTarget(n.kind);
          const Icon = ATTENTION_ICON[n.kind] ?? IconAlertTriangle;
          return (
            <li key={`${n.kind}-${i}`}>
              <span className="hj-ov-alert-icon" aria-hidden>
                <Icon size={16} stroke={1.7} />
              </span>
              <div style={{ minWidth: 0 }}>
                <p>{n.label}</p>
                {a && canOpen(a.to.split(/[?#]/)[0]) ? (
                  <Anchor component={Link} to={a.to} size="xs" fw={500}>
                    {a.action}
                  </Anchor>
                ) : null}
              </div>
            </li>
          );
        })}
      </ul>
    </Tile>
  );
}

/** A check mark that draws itself once (styles.css .hj-draw; still under reduced motion). */
function Check({ size }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden focusable="false">
      <path
        className="hj-draw"
        pathLength="1"
        d="M5.5 12.5l4.2 4.2L18.5 7.8"
        stroke="currentColor"
        strokeWidth={2.4}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/**
 * The calm tile that stands in for the numbers that are zero. When nothing needs anyone (no one late or absent,
 * nothing waiting for a decision, no open exception, no alert) it is the one "All clear" across the row; otherwise it
 * lists what is clear beside the tiles of what is not. `items`: [{key, text, note?}].
 */
export function ClearTile({ items, all, sentence, note, span }) {
  if (all)
    return (
      <Tile span={span} className="hj-ov-clear" data-all>
        <span className="hj-ov-clear-mark">
          <Check size={26} />
        </span>
        <div style={{ minWidth: 0 }}>
          <h3 className="hj-ov-clear-title">All clear</h3>
          <p className="hj-ov-sub">{sentence}</p>
          {note ? <p className="hj-ov-sub">{note}</p> : null}
        </div>
      </Tile>
    );
  return (
    <Tile span={span} className="hj-ov-clear">
      <TileHead title="Clear" />
      <ul className="hj-ov-clear-list">
        {items.map((i) => (
          <li key={i.key}>
            <IconCheck size={16} stroke={2} aria-hidden />
            <span>
              {i.text}
              {i.note ? <small>{i.note}</small> : null}
            </span>
          </li>
        ))}
      </ul>
    </Tile>
  );
}
