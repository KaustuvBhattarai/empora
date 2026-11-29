import { Button, Group, Modal, Stack, Text } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useCallback, useEffect, useRef, useState } from 'react';
import { auth as authApi } from '../api';
import { useAuth } from '../auth/AuthProvider';
import { fmtTime } from '../lib/format';
import { countdown, DEFAULT_IDLE_MS, idleStep, inputAt, noteInput, touchedAt } from '../lib/session';
import { FRONT_DIALOG_Z } from '../lib/unsaved';

const INPUT_EVENTS = ['pointerdown', 'keydown', 'wheel', 'touchstart'];
/** How long before the session's fixed end (12 hours after signing in) the person is told to save their work. */
const END_NOTICE_MS = 10 * 60 * 1000;

/**
 * The idle sign-out (UX-002, UX-014). The server ends a session after an hour without activity; background refreshes
 * no longer count, so an unattended tab really does reach that limit. This component:
 *
 * - passes the person's own input on to the server (one ordinary request every few minutes while they work), so typing
 *   a long form without saving does not count as idle;
 * - two minutes before the limit asks "Are you still there?", and any key, click or the button keeps them signed in;
 * - at the limit signs out here as well, and the sign-in page says why and returns to the same page;
 * - ten minutes before the session's fixed end (it cannot be extended) says when it ends, so work can be saved.
 *
 * The times are shared by every open tab (lib/session), so one tab in use keeps the others from signing out.
 */
export function SessionTimeout() {
  const { session, endIdleSession, logout } = useAuth();
  const idleMs = (session?.idleSeconds ?? 0) * 1000 || DEFAULT_IDLE_MS;
  const [leftMs, setLeftMs] = useState(null);
  const pinging = useRef(false);
  const endNoticeShown = useRef(false);

  const keepAlive = useCallback(async () => {
    if (pinging.current) return;
    pinging.current = true;
    try {
      await authApi.me();
    } catch {
      /* a 401 here is the server's sign-out, which AuthProvider handles */
    } finally {
      pinging.current = false;
    }
  }, []);

  useEffect(() => {
    const onInput = () => noteInput();
    for (const e of INPUT_EVENTS) window.addEventListener(e, onInput, { capture: true, passive: true });
    return () => {
      for (const e of INPUT_EVENTS) window.removeEventListener(e, onInput, { capture: true });
    };
  }, []);

  useEffect(() => {
    const tick = () => {
      const step = idleStep({ now: Date.now(), touchedAt: touchedAt(), inputAt: inputAt(), idleMs });
      if (step.action === 'keepalive') {
        setLeftMs(null);
        void keepAlive();
      } else if (step.action === 'signout') {
        setLeftMs(null);
        void endIdleSession();
      } else if (step.action === 'warn') setLeftMs(step.leftMs);
      else setLeftMs(null);

      const ends = session?.expiresAt ? Date.parse(session.expiresAt) : NaN;
      if (!endNoticeShown.current && Number.isFinite(ends) && ends - Date.now() <= END_NOTICE_MS && ends > Date.now()) {
        endNoticeShown.current = true;
        notifications.show({
          title: 'Your session ends soon',
          message: `For your security every session ends 12 hours after signing in. This one ends at ${fmtTime(new Date(ends))}: save your work before then. You will be asked to sign in again.`,
          color: 'blue',
          autoClose: false,
        });
      }
    };
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [idleMs, keepAlive, endIdleSession, session?.expiresAt]);

  const stay = () => {
    setLeftMs(null);
    void keepAlive();
  };

  return (
    <Modal
      opened={leftMs !== null}
      onClose={stay}
      title="Are you still there?"
      size="sm"
      withCloseButton={false}
      closeOnClickOutside={false}
      zIndex={FRONT_DIALOG_Z}
    >
      <Stack gap="md">
        <Text size="sm">
          For your security, Hajiri signs you out after an hour without activity. Unless you continue, you will be signed out in{' '}
          <span className="mono">{countdown(leftMs ?? 0)}</span>.
        </Text>
        <Group justify="flex-end" gap="sm">
          <Button variant="default" onClick={() => void logout()}>
            Sign out now
          </Button>
          <Button onClick={stay} data-autofocus>
            Stay signed in
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
