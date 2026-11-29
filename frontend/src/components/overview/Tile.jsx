import { IconChevronRight } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import './overview.css';

/**
 * Where a tile sits in the Overview's grid: how many of twelve columns it takes on a wide sheet (`lg`), of two on a
 * tablet (`md`) and how many rows it spans on the wide grid. A phone always shows one column.
 */
export function place({ lg = 12, md = 2, rows = 1 } = {}) {
  return { '--ov-lg': lg, '--ov-md': md, '--ov-rows': rows };
}

/** A solid tile of the grid. `to` makes the whole tile one link (it then rises under the pointer). */
export function Tile({ to, span, className, style, children, ...rest }) {
  const cls = ['hj-ov-tile', to ? 'hj-lift' : null, className].filter(Boolean).join(' ');
  const css = { ...place(span), ...style };
  if (to)
    return (
      <Link to={to} className={cls} style={css} {...rest}>
        {children}
      </Link>
    );
  return (
    <section className={cls} style={css} {...rest}>
      {children}
    </section>
  );
}

/** A tile's heading: the title (an h3 under the section's h2), a line of context, and an optional corner link. */
export function TileHead({ title, subtitle, id, action }) {
  return (
    <header className="hj-ov-head">
      <div>
        <h3 className="hj-ov-title" id={id}>
          {title}
        </h3>
        {subtitle ? <p className="hj-ov-sub">{subtitle}</p> : null}
      </div>
      {action}
    </header>
  );
}

/** A small link in a tile's corner ("Team calendar ›"); nothing when the person cannot open the page. */
export function CornerLink({ to, children }) {
  return to ? (
    <Link to={to} className="hj-ov-corner">
      {children}
      <IconChevronRight size={14} stroke={1.8} aria-hidden />
    </Link>
  ) : null;
}

/** The chevron of a tile that opens its records. */
export function Go() {
  return <IconChevronRight className="hj-ov-go" size={16} stroke={1.8} aria-hidden />;
}
