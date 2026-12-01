import { Box, Button, Group, Paper, ScrollArea, SegmentedControl, Select, Stack, TextInput } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import { IconSearch, IconSignature } from '@tabler/icons-react';
import { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { esign } from '../../api/esign';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, LoadingState } from '../../components/feedback';
import { PageHeader } from '../../components/PageHeader';
import { FolderNav } from '../../components/esign/FolderNav';
import { RequestDrawer, VoidModal } from '../../components/esign/RequestDrawer';
import { SendWizard } from '../../components/esign/SendWizard';
import { SignDocument } from '../../components/esign/SignDocument';
import { SigningRow } from '../../components/esign/SigningRow';
import {
  byDirection,
  defaultFolder,
  FOLDERS,
  folderCounts,
  foldersFor,
  mergeRequests,
  parseFolder,
  visibleRows,
} from '../../components/esign/signingFolders';
import { plural, todayNpt } from '../../lib/format';
import { PHONE } from '../../lib/media';
import { allows } from '../../lib/navigation';
import { toast } from '../../lib/toast';
import { useAccess, useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';

const ICON = { size: 16, stroke: 1.6 };
const SORTS = [
  { value: 'newest', label: 'Newest first' },
  { value: 'oldest', label: 'Oldest first' },
  { value: 'due', label: 'Due date' },
];

/**
 * Signing, in folders as in DocuSign: documents sent to me to sign (everyone) and, for HR, the company's documents sent
 * for signing, merged by id. ?folder= picks the folder; ?doc=<id> (a copied signing link) opens that document.
 */
export default function SigningPage() {
  const ctx = useAccess();
  const canOpen = useCanOpen();
  const isHr = allows({ roles: ['hr'] }, ctx);
  const phone = useMediaQuery(PHONE, false, { getInitialValueInEffect: false });
  const [params, setParams] = useSearchParams();

  const mineQ = useQuery(() => esign.mine(), []);
  const sentQ = useQuery(() => (isHr ? esign.list() : Promise.resolve({ requests: [] })), [isHr]);
  // Ready once both lists came back (or failed); stays ready while they reload, so an open document stays open.
  const ready = !!((mineQ.data || mineQ.error) && (sentQ.data || sentQ.error));
  const reload = () => Promise.all([mineQ.reload(), sentQ.reload()]);
  const rows = useMemo(() => mergeRequests(mineQ.data?.requests, sentQ.data?.requests), [mineQ.data, sentQ.data]);

  const [direction, setDirection] = useState('all');
  const [search, setSearch] = useState('');
  const [sort, setSort] = useState('newest');
  const shown = useMemo(() => byDirection(rows, isHr ? direction : 'all'), [rows, direction, isHr]);
  const counts = useMemo(() => folderCounts(shown), [shown]);
  const folders = foldersFor(isHr);
  const folder = parseFolder(params.get('folder'), isHr) ?? defaultFolder(counts, { isHr, employee: ctx.employee });
  const list = useMemo(() => visibleRows(shown, { folder, search, sort }), [shown, folder, search, sort]);
  const today = todayNpt();

  const [editing, setEditing] = useState(null); // {} for new, or a draft request
  const [signing, setSigning] = useState(null);
  const [details, setDetails] = useState(null);
  const [voiding, setVoiding] = useState(null);
  const [busy, setBusy] = useState(null);

  // ?doc=<id>: a signer opens it to sign; HR opens the details of one they did not receive.
  const docParam = params.get('doc');
  const docRow = docParam ? rows.find((r) => r.id === docParam) : null;
  const docAsDetails = !!(docParam && ready && isHr && docRow && !docRow.received);
  const signId = signing ?? (docParam && ready && !docAsDetails ? docParam : null);
  const detailsId = details ?? (docAsDetails ? docParam : null);

  const setParam = (key, value) =>
    setParams(
      (p) => {
        const next = new URLSearchParams(p);
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: key === 'doc' },
    );
  const closeDoc = () => {
    setSigning(null);
    setDetails(null);
    if (docParam) setParam('doc', null);
  };

  const act = async (key, fn, ok) => {
    setBusy(key);
    try {
      await fn();
      if (ok) toast.ok(ok);
      await reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(null);
    }
  };

  const on = {
    sign: (r) => setSigning(r.id),
    open: (r) => setSigning(r.id),
    details: (r) => setDetails(r.id),
    edit: async (r) => {
      try {
        setEditing((await esign.get(r.id)).request);
      } catch (e) {
        toast.err(e);
      }
    },
    send: (r) => act(`send:${r.id}`, () => esign.send(r.id), 'Sent for signing.'),
    remind: (r) => act(`remind:${r.id}`, () => esign.remind(r.id), 'Reminder sent.'),
    void: (r) => setVoiding(r),
  };

  // Sending or editing a draft: the wizard takes the page's place (Back or Escape returns to the list).
  if (editing)
    return (
      <SendWizard
        draft={editing.id ? editing : null}
        onClose={() => setEditing(null)}
        onSaved={async (r) => {
          setEditing(null);
          await reload();
          setDetails(r.id);
        }}
      />
    );

  const error = mineQ.error ? mineQ : sentQ.error ? sentQ : null;
  const current = FOLDERS.find((f) => f.id === folder);
  const filtered = !!search.trim();

  return (
    <Stack gap="md">
      <PageHeader
        title="Signing"
        subtitle={counts.action ? `${plural(counts.action, 'document is', 'documents are')} waiting for your signature.` : undefined}
        actions={
          <Group gap="xs">
            {canOpen('/me/profile/signature') ? (
              <Button component={Link} to="/me/profile/signature" variant="default" leftSection={<IconSignature {...ICON} />}>
                My signature
              </Button>
            ) : null}
            {isHr ? (
              <Button leftSection={<IconSignature {...ICON} />} onClick={() => setEditing({})}>
                Send a document
              </Button>
            ) : null}
          </Group>
        }
      />
      <Box style={phone ? undefined : { display: 'grid', gridTemplateColumns: '220px minmax(0, 1fr)', gap: 'var(--mantine-spacing-lg)' }}>
        <Box mb={phone ? 'sm' : 0}>
          <FolderNav folders={folders} counts={counts} value={folder} onChange={(f) => setParam('folder', f)} phone={phone} />
        </Box>
        <Stack gap="sm" style={{ minWidth: 0 }}>
          <Group gap="sm" wrap="wrap">
            {isHr ? (
              <ScrollArea type="never">
                <SegmentedControl
                  aria-label="Direction"
                  value={direction}
                  onChange={setDirection}
                  data={[
                    { value: 'all', label: 'All' },
                    { value: 'received', label: 'Received' },
                    { value: 'sent', label: 'Sent' },
                  ]}
                />
              </ScrollArea>
            ) : null}
            <TextInput
              aria-label="Search by title"
              placeholder="Search by title"
              leftSection={<IconSearch {...ICON} />}
              value={search}
              onChange={(e) => setSearch(e.currentTarget.value)}
              style={{ flex: '1 1 200px' }}
              maw={phone ? undefined : 320}
            />
            <Select
              aria-label="Sort"
              allowDeselect={false}
              value={sort}
              onChange={(v) => v && setSort(v)}
              data={SORTS}
              w={phone ? '100%' : 160}
            />
          </Group>

          {error ? <ErrorState error={error.errorDetail ?? error.error} onRetry={reload} /> : null}
          {!ready && !rows.length ? <LoadingState /> : null}
          {ready && !error && !list.length ? (
            <EmptyState
              icon={<IconSignature size={28} stroke={1.4} />}
              title={filtered ? 'No documents match' : `Nothing in ${current?.label ?? 'this folder'}`}
              hint={
                filtered
                  ? 'Try another search or folder.'
                  : folder === 'all' && isHr
                    ? 'Upload an offer letter, contract or policy and choose who signs it.'
                    : folder === 'all'
                      ? 'Documents HR sends you to sign appear here.'
                      : current?.empty
              }
            />
          ) : null}
          {list.length ? (
            phone ? (
              <Stack gap="xs">
                {list.map((r) => (
                  <SigningRow key={r.id} r={r} phone today={today} isHr={isHr} busy={busy} on={on} />
                ))}
              </Stack>
            ) : (
              <Paper withBorder radius="md" style={{ overflow: 'hidden' }}>
                {list.map((r) => (
                  <SigningRow key={r.id} r={r} today={today} isHr={isHr} busy={busy} on={on} />
                ))}
              </Paper>
            )
          ) : null}
        </Stack>
      </Box>

      {signId ? (
        <SignDocument
          id={signId}
          onClose={closeDoc}
          onDone={async () => {
            closeDoc();
            await reload();
          }}
        />
      ) : null}
      {isHr ? (
        <RequestDrawer
          id={detailsId}
          onClose={closeDoc}
          onChanged={reload}
          onEdit={(r) => {
            closeDoc();
            setEditing(r);
          }}
        />
      ) : null}
      <VoidModal
        opened={!!voiding}
        onClose={() => setVoiding(null)}
        busy={busy === 'void'}
        onVoid={(reason) => act('void', () => esign.void(voiding.id, reason), 'Voided.').then(() => setVoiding(null))}
      />
    </Stack>
  );
}
