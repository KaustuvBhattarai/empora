import { Button, Group, Stack, Text, ThemeIcon, Title } from '@mantine/core';
import { IconAlertTriangle, IconHome, IconRefresh } from '@tabler/icons-react';
import { Component } from 'react';
import { isChunkError, reportClientError } from '../lib/clientErrors';

/**
 * Keeps a crash inside the part of the screen it happened in (UX-001). Layout wraps each page in one, keyed on the
 * address, so a page that throws shows "This page could not be shown" while the menu and toolbar keep working, and
 * moving to another page clears it. main.jsx puts one more around the whole app (`full`), for a crash in the frame.
 * Each crash is reported to the server log (lib/clientErrors) under the reference code the panel shows.
 */
export class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null, reference: null };
    this.retry = () => this.setState({ error: null, reference: null });
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    this.setState({ reference: reportClientError(error, info?.componentStack) });
  }

  componentDidUpdate(prev) {
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.retry();
  }

  render() {
    if (!this.state.error) return this.props.children;
    return <CrashPanel error={this.state.error} reference={this.state.reference} onRetry={this.retry} full={this.props.full} />;
  }
}

/**
 * What a person sees instead of a broken page: what happened, the reference to quote, and two ways on. A release that
 * replaced the app's files offers a reload instead (trying again would load the same missing file).
 */
export function CrashPanel({ error, reference, onRetry, full }) {
  const stale = isChunkError(error);
  const reload = () => window.location.reload();
  return (
    <Stack
      align="center"
      gap={8}
      ta="center"
      py={full ? 96 : 56}
      px="md"
      role="alert"
      style={full ? { minHeight: '100vh', justifyContent: 'center', background: 'var(--hj-canvas)' } : undefined}
    >
      <ThemeIcon variant="light" color={stale ? 'blue' : 'orange'} size={44} radius="xl" aria-hidden>
        {stale ? <IconRefresh size={22} stroke={1.8} /> : <IconAlertTriangle size={22} stroke={1.8} />}
      </ThemeIcon>
      <Title order={1} fz={22} mt={4}>
        {stale ? 'A new version of Hajiri is ready' : 'This page could not be shown'}
      </Title>
      <Text c="dimmed" size="sm" maw={480}>
        {stale
          ? 'Hajiri was updated while this page was open. Reload to continue with the new version.'
          : 'Something went wrong while showing this page. It has been reported. You can try again, or go to your home page and carry on from there.'}
      </Text>
      {reference && !stale ? (
        <Text size="sm" c="dimmed">
          Reference <span className="mono">{reference}</span>
        </Text>
      ) : null}
      <Group mt="sm" justify="center">
        {stale ? (
          <Button onClick={reload} leftSection={<IconRefresh size={16} stroke={1.8} />}>
            Reload
          </Button>
        ) : (
          <>
            <Button onClick={full ? reload : onRetry} leftSection={<IconRefresh size={16} stroke={1.8} />}>
              Try again
            </Button>
            {/* A plain link: it works even when the router itself is what failed. */}
            <Button component="a" href="/" variant="default" leftSection={<IconHome size={16} stroke={1.8} />}>
              Go to your home page
            </Button>
          </>
        )}
      </Group>
    </Stack>
  );
}
