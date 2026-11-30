import { Anchor } from '@mantine/core';
import { Fragment } from 'react';
import { noticeBlocks } from '../../lib/notices';

function Parts({ parts }) {
  return parts.map((p, i) => {
    if (p.t === 'b') return <strong key={i}>{p.v}</strong>;
    if (p.t === 'i') return <em key={i}>{p.v}</em>;
    if (p.t === 'a')
      return (
        <Anchor key={i} href={p.href} target="_blank" rel="noopener noreferrer" inherit>
          {p.v}
        </Anchor>
      );
    return <Fragment key={i}>{p.v}</Fragment>;
  });
}

/**
 * A notice's text with the small Markdown subset (docs/rigo-parity EV-12): paragraphs, bulleted and numbered lists,
 * bold, italic and web links. Built as elements, never as HTML.
 */
export function NoticeBody({ text, className }) {
  return (
    <div className={className} style={{ overflowWrap: 'anywhere' }}>
      {noticeBlocks(text).map((b, i) => {
        if (b.type === 'p')
          return (
            <p key={i} style={{ margin: '0 0 8px' }}>
              {b.lines.map((l, j) => (
                <Fragment key={j}>
                  {j ? <br /> : null}
                  <Parts parts={l} />
                </Fragment>
              ))}
            </p>
          );
        const List = b.type === 'ul' ? 'ul' : 'ol';
        return (
          <List key={i} style={{ margin: '0 0 8px', paddingLeft: 20 }}>
            {b.items.map((it, j) => (
              <li key={j}>
                <Parts parts={it} />
              </li>
            ))}
          </List>
        );
      })}
    </div>
  );
}
