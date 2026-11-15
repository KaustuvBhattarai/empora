import { Anchor, Text } from '@mantine/core';
import { useCallback, useLayoutEffect, useRef, useState } from 'react';
import { useElementWidth } from './charts/useElementWidth';

/**
 * Text cut to a few lines with "Read more" to show the rest in place (audit 03 R7, T26). The link appears only when
 * the text is actually cut, and the full text is always in the page for screen readers and search.
 */
export function ExpandableText({ children, lines = 3, more = 'Read more', less = 'Show less', ...textProps }) {
  const ref = useRef(null);
  const [open, setOpen] = useState(false);
  const [cut, setCut] = useState(false);
  const [widthRef, width] = useElementWidth();
  const setRef = useCallback(
    (node) => {
      ref.current = node;
      widthRef(node);
    },
    [widthRef],
  );

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || open) return;
    setCut(el.scrollHeight - el.clientHeight > 1);
  }, [children, lines, width, open]);

  return (
    <div>
      {/* Cut, the paragraphs run together so the preview is full lines of text; opened, they keep their breaks. */}
      <Text ref={setRef} lineClamp={open ? undefined : lines} style={{ whiteSpace: open ? 'pre-line' : 'normal' }} {...textProps}>
        {children}
      </Text>
      {cut || open ? (
        <Anchor component="button" type="button" size="sm" mt={4} onClick={() => setOpen((o) => !o)} aria-expanded={open}>
          {open ? less : more}
        </Anchor>
      ) : null}
    </div>
  );
}
