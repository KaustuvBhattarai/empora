import { IconChevronUp, IconPlus } from '@tabler/icons-react';
import { memo } from 'react';
import { OUT_LABEL } from '../../../api/attendanceTools';
import { PersonAvatar } from '../../../components/people/PersonAvatar';

/** The words under a person's name: their team, a headship and an acting or deputation role. Dot and word, no colour. */
export function nodeTags(n, reports) {
  const tags = [];
  if (reports) tags.push(`${reports} ${reports === 1 ? 'report' : 'reports'}`);
  const head = n.head_acting ? 'Acting head' : 'Head';
  // The unit is already on the card when it is the person's own department.
  if (n.head_of && n.head_of !== n.unit_name) tags.push(`${head} · ${n.head_of}`);
  else if (n.head_of || n.is_head) tags.push(head);
  const t = n.temp_assignment;
  if (t && typeof t === 'object') {
    const label = t.label || n.designation;
    tags.push(`${t.kind === 'deputation' ? 'Deputation' : 'Acting'}${label ? ` · ${label}` : ''}`);
  } else if (t) tags.push(n.designation ? `Acting · ${n.designation}` : 'Acting');
  return tags;
}

export const nodeTitle = (n) => n.functional_title || n.designation || '';

/**
 * One person (or open role) on the chart: a solid card at its place in the world. Memoised: it takes numbers, strings
 * and flags only, and the handlers are stable, so a camera move or a change elsewhere does not draw it again.
 * Position changes glide (orgchart.css); the toggle capsule straddles the bottom edge, or the right edge in a column.
 */
export const OrgNode = memo(function OrgNode({
  id,
  x,
  y,
  w,
  h,
  level,
  setsize,
  posinset,
  root,
  stacked,
  n,
  reports,
  kids,
  hidden,
  open,
  selected,
  chain,
  current,
  dim,
  away,
  pulse,
  onToggle,
  onPress,
  onOpen,
  onFocusNode,
}) {
  const tags = nodeTags(n, reports);
  const title = nodeTitle(n);
  const awayLabel = away ? `${OUT_LABEL[away.kind] ?? 'Away'} today${away.detail ? `: ${away.detail}` : ''}` : null;
  return (
    <div
      className="oc-node"
      data-key={id}
      data-root={root || undefined}
      data-selected={selected || undefined}
      data-chain={chain || undefined}
      data-dim={dim || undefined}
      data-stacked={stacked || undefined}
      data-pulse={pulse ? (pulse % 2 ? 'a' : 'b') : undefined}
      style={{ transform: `translate(${x}px, ${y}px)`, width: w, height: h, '--oc-d': level - 1, '--oc-i': Math.min(posinset, 12) }}
      role="treeitem"
      aria-level={level}
      aria-setsize={setsize}
      aria-posinset={posinset}
      aria-expanded={kids ? open : undefined}
      aria-selected={selected}
      aria-label={[n.name_en, title, n.unit_name, ...tags, awayLabel].filter(Boolean).join(', ')}
      tabIndex={current ? 0 : -1}
      onClick={() => onPress(id)}
      onDoubleClick={() => onOpen(id)}
      onFocus={() => onFocusNode(id)}
    >
      <div className="oc-card">
        <div className="oc-av">
          <PersonAvatar id={id} name={n.name_en} hasAvatar={n.has_avatar} size={root ? 56 : 44} />
          {away ? <span className="oc-away" data-kind={away.kind} role="img" aria-label={awayLabel} title={awayLabel} /> : null}
        </div>
        <div className="oc-body" aria-hidden>
          {n.unit_name ? <div className="oc-dept">{n.unit_name}</div> : null}
          <div className="oc-name">{n.name_en || 'Name hidden'}</div>
          {title ? <div className="oc-title">{title}</div> : null}
          {tags.length ? (
            <div className="oc-tags">
              {tags.map((t) => (
                <span key={t} className="oc-tag">
                  <span>{t}</span>
                </span>
              ))}
            </div>
          ) : null}
        </div>
      </div>
      {kids ? (
        <span
          className="oc-cap"
          data-open={open || undefined}
          aria-hidden
          title={open ? 'Collapse' : `Show ${hidden} more`}
          onClick={(e) => {
            e.stopPropagation();
            onToggle(id);
          }}
          onDoubleClick={(e) => e.stopPropagation()}
        >
          {open ? <IconChevronUp size={13} stroke={2.2} /> : <span className="num">+{hidden}</span>}
        </span>
      ) : null}
    </div>
  );
});

/** A role HR is hiring for, drawn where it will sit: a dashed outline, no photo. */
export const OrgRoleNode = memo(function OrgRoleNode({
  id,
  x,
  y,
  w,
  h,
  level,
  setsize,
  posinset,
  role,
  dim,
  current,
  onOpen,
  onFocusNode,
}) {
  const title = role.title || role.designation || 'Untitled role';
  const count = role.open > 1 ? `${role.open} open` : '1 open';
  return (
    <div
      className="oc-node oc-role"
      data-key={id}
      data-dim={dim || undefined}
      style={{ transform: `translate(${x}px, ${y}px)`, width: w, height: h, '--oc-d': level - 1, '--oc-i': Math.min(posinset, 12) }}
      role="treeitem"
      aria-level={level}
      aria-setsize={setsize}
      aria-posinset={posinset}
      aria-label={`Open role: ${title}${role.unit_name ? `, ${role.unit_name}` : ''}, ${count}`}
      tabIndex={current ? 0 : -1}
      onClick={() => onOpen(id)}
      onFocus={() => onFocusNode(id)}
    >
      <div className="oc-card">
        <div className="oc-av oc-role-av" aria-hidden>
          <IconPlus size={18} stroke={1.8} />
        </div>
        <div className="oc-body" aria-hidden>
          <div className="oc-dept">Open role</div>
          <div className="oc-name">{title}</div>
          <div className="oc-title">{[role.unit_name, count].filter(Boolean).join(' · ')}</div>
        </div>
      </div>
    </div>
  );
});
