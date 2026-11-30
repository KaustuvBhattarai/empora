import {
  Alert,
  Button,
  Group,
  MultiSelect,
  Modal,
  NumberInput,
  Paper,
  Progress,
  ScrollArea,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconArchive, IconBell, IconCheck, IconEye, IconFilePlus, IconPlus, IconPrinter, IconSearch, IconX } from '@tabler/icons-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { settings as settingsApi } from '../../api';
import { documents as docsApi, nptDateOf } from '../../api/documents';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, LoadingState } from '../../components/feedback';
import { FileUpload } from '../../components/FileUpload';
import { ResourceListsDrawer } from './ResourceLists';
import { RichTextEditor } from '../../components/RichTextEditor';
import { StatStrip } from '../../components/Kpi';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { CategoryBadge, StatusPill } from '../../components/StatusBadge';
import { fmtDate } from '../../lib/format';
import { cleanInputs, DEFAULT_MARGINS, EVENT_KINDS, textToHtml, withInputs } from '../../lib/letterTemplates';
import { toast } from '../../lib/toast';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { LicencesSection } from './LicencesSection';
import { ExpiryText } from './EmployeeDocuments';
import { EventLettersPanel } from './EventLetters';
import { IssueLetterDrawer, LetterFrame, LetterTable, RequestList } from './Letters';
import { CustomPlaceholdersCard, InputsTable, PageFields, PlaceholderPanel } from './TemplateParts';

const ICON = { size: 16, stroke: 1.6 };
// ---------------------------------------------------------------- to review
/** The employee a document belongs to, linked to their record when the viewer can open it. */
function Who({ d }) {
  const canOpen = useCanOpen();
  const to = `/employees/${d.employee_id}`;
  return (
    <div>
      {canOpen(to) ? (
        <Text size="sm" component={Link} to={to}>
          {d.name_en}
        </Text>
      ) : (
        <Text size="sm">{d.name_en}</Text>
      )}
      <Text size="xs" c="dimmed">
        {d.emp_code}
      </Text>
    </div>
  );
}

/** Scrolls a section of this page into view (a count above opens the list it counts). */
function jumpTo(id) {
  requestAnimationFrame(() => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' }));
}

function ReviewSection() {
  const [f, setFilters] = useUrlFilters({ expiry: '' });
  const q = useQuery(() => docsApi.queue(30), []);
  const reqs = useQuery(() => docsApi.requests({ status: 'open' }), []);
  const [issuing, setIssuing] = useState(null);
  const [rejecting, setRejecting] = useState(null);
  const [reason, setReason] = useState('');
  const pending = q.data?.pending ?? [];
  const expiring = q.data?.expiring ?? [];
  const verify = async (d) => {
    try {
      await docsApi.verify(d.id, 'verify');
      toast.ok(`${d.title} verified.`);
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const reject = async () => {
    if (!rejecting) return;
    try {
      await docsApi.verify(rejecting.id, 'reject', reason.trim());
      toast.ok('Sent back to the employee.');
      setRejecting(null);
      setReason('');
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const isExpired = (d) => (d.days_left ?? 0) < 0;
  const expired = expiring.filter(isExpired).length;
  // The expiring list can show only the expired or only the not-yet-expired documents; the choice is in the URL.
  const expiry = ['soon', 'expired'].includes(f.expiry) ? f.expiry : '';
  const expiringRows =
    expiry === 'expired' ? expiring.filter(isExpired) : expiry === 'soon' ? expiring.filter((d) => !isExpired(d)) : expiring;
  const showExpiry = (v) => {
    setFilters({ expiry: expiry === v ? '' : v });
    jumpTo('expiring');
  };
  const requests = reqs.data?.requests ?? [];
  return (
    <Stack gap="xl">
      {q.data ? (
        <StatStrip
          label="Documents and letters waiting"
          stats={[
            {
              key: 'p',
              label: 'Documents to verify',
              value: pending.length,
              ...(pending.length ? { tone: 'warn' } : {}),
              help: 'Documents employees uploaded that nobody has checked against the original yet.',
              ...(pending.length ? { onClick: () => jumpTo('to-verify') } : {}),
            },
            {
              key: 'r',
              label: 'Letter requests',
              value: reqs.data ? requests.length : null,
              ...(requests.length ? { tone: 'warn' } : {}),
              help: 'Letters employees asked for (salary certificates, experience letters) that are not issued yet.',
              ...(requests.length ? { onClick: () => jumpTo('letter-requests') } : {}),
            },
            {
              key: 'e',
              label: 'Expiring in 30 days',
              value: expiring.length - expired,
              help: 'Documents whose expiry date is today or within the next 30 days.',
              ...(expiring.length - expired || expiry === 'soon' ? { onClick: () => showExpiry('soon'), active: expiry === 'soon' } : {}),
            },
            {
              key: 'x',
              label: 'Expired',
              value: expired,
              ...(expired ? { tone: 'bad' } : {}),
              help: 'Documents whose expiry date has passed and that have not been replaced.',
              ...(expired || expiry === 'expired' ? { onClick: () => showExpiry('expired'), active: expiry === 'expired' } : {}),
            },
          ]}
        />
      ) : null}
      <div>
        <SectionTitle id="to-verify" hint="Uploads by employees wait here until you check them against the original.">
          Documents to verify
        </SectionTitle>
        <DataTable
          rows={pending}
          rowKey={(d) => d.id}
          loading={q.loading}
          error={q.error}
          onRetry={() => void q.reload()}
          emptyTitle="Nothing to verify"
          emptyHint="New uploads by employees will appear here."
          columns={[
            {
              key: 'emp',
              header: 'Employee',
              render: (d) => <Who d={d} />,
            },
            {
              key: 'doc',
              header: 'Document',
              render: (d) => (
                <div>
                  <Text size="sm">{d.title}</Text>
                  <Text size="xs" c="dimmed">
                    {d.category_name}
                    {d.version > 1 ? ` · version ${d.version}` : ''}
                  </Text>
                </div>
              ),
            },
            { key: 'exp', header: 'Expiry', render: (d) => <ExpiryText date={d.expiry_date} /> },
            { key: 'at', header: 'Uploaded', render: (d) => <Text size="sm">{fmtDate(nptDateOf(d.created_at))}</Text> },
            {
              key: 'act',
              header: '',
              align: 'right',
              render: (d) => (
                <Group gap={4} justify="flex-end" wrap="nowrap">
                  <Button
                    size="compact-sm"
                    variant="subtle"
                    leftSection={<IconEye size={14} />}
                    component="a"
                    href={docsApi.fileUrl(d.id)}
                    target="_blank"
                    rel="noopener"
                  >
                    Open
                  </Button>
                  <Button size="compact-sm" leftSection={<IconCheck size={14} />} onClick={() => verify(d)}>
                    Verify
                  </Button>
                  <Button
                    size="compact-sm"
                    variant="default"
                    leftSection={<IconX size={14} />}
                    onClick={() => {
                      setRejecting(d);
                      setReason('');
                    }}
                  >
                    Send back
                  </Button>
                </Group>
              ),
            },
          ]}
        />
      </div>
      <div>
        <SectionTitle
          id="letter-requests"
          hint="Employees ask for these from their profile. Preparing one issues it with the next reference number."
        >
          Letter requests
        </SectionTitle>
        {reqs.error ? (
          <ErrorState title="Could not load the letter requests" error={reqs.error} onRetry={() => void reqs.reload()} />
        ) : reqs.loading && !reqs.data ? (
          <LoadingState label="Loading the letter requests" lines={2} />
        ) : requests.length ? (
          <RequestList requests={requests} hr onIssue={(r) => setIssuing(r)} />
        ) : (
          <EmptyState
            compact
            title="No open letter requests"
            hint="Requests for salary certificates, experience letters and similar appear here."
          />
        )}
      </div>
      <div>
        <SectionTitle
          id="expiring"
          hint="Passports, licences and other documents expiring within 30 days, or already expired. Reminders go out automatically at 30, 7 and 0 days."
          actions={
            <SegmentedControl
              size="xs"
              value={expiry || 'all'}
              onChange={(v) => setFilters({ expiry: v === 'all' ? '' : v })}
              aria-label="Which documents"
              data={[
                { value: 'all', label: 'All' },
                { value: 'soon', label: 'Expiring' },
                { value: 'expired', label: 'Expired' },
              ]}
            />
          }
        >
          Expiring documents
        </SectionTitle>
        <DataTable
          rows={expiringRows}
          rowKey={(d) => d.id}
          loading={q.loading}
          error={q.error}
          onRetry={() => void q.reload()}
          emptyTitle={expiry === 'expired' ? 'Nothing has expired' : 'Nothing expiring soon'}
          emptyHint="Add expiry dates to passports, licences and permits to track them here."
          columns={[
            {
              key: 'emp',
              header: 'Employee',
              render: (d) => <Who d={d} />,
            },
            { key: 'doc', header: 'Document', render: (d) => <Text size="sm">{d.title}</Text> },
            { key: 'exp', header: 'Expiry', render: (d) => <ExpiryText date={d.expiry_date} /> },
            {
              key: 'act',
              header: '',
              align: 'right',
              render: (d) => (
                <Button size="compact-sm" variant="subtle" component="a" href={docsApi.fileUrl(d.id)} target="_blank" rel="noopener">
                  Open
                </Button>
              ),
            },
          ]}
        />
      </div>
      <IssueLetterDrawer
        opened={!!issuing}
        onClose={() => setIssuing(null)}
        request={issuing}
        onIssued={() => {
          void reqs.reload();
        }}
      />
      <Drawer opened={!!rejecting} onClose={() => setRejecting(null)} size="sm" title={<Text fw={600}>Send back {rejecting?.title}</Text>}>
        <Stack gap="md">
          <Text size="sm">{rejecting?.name_en} will be asked to upload it again with your reason.</Text>
          <Textarea
            label="Reason"
            required
            autosize
            minRows={2}
            maxLength={300}
            value={reason}
            onChange={(e) => setReason(e.currentTarget.value)}
            placeholder="e.g. The scan is cut off; please upload both sides."
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setRejecting(null)}>
              Cancel
            </Button>
            <Button color="red" disabled={!reason.trim()} onClick={reject}>
              Send back
            </Button>
          </Group>
        </Stack>
      </Drawer>
    </Stack>
  );
}

// ---------------------------------------------------------------- letters register
const LETTER_TYPES = [
  { value: 'event', label: 'Event letters' },
  { value: 'other', label: 'Other letters' },
];

/** Letters: the log of issued letters (RigoHR's Letter Generation History) and the event letter queue (EV-17). */
function LettersSection() {
  const [f, setFilters] = useUrlFilters({ view: 'issued' });
  return (
    <Stack gap="md">
      <ScrollArea type="never">
        <SegmentedControl
          value={f.view === 'events' ? 'events' : 'issued'}
          onChange={(v) => setFilters({ view: v })}
          data={[
            { value: 'issued', label: 'Issued letters' },
            { value: 'events', label: 'Event letters' },
          ]}
        />
      </ScrollArea>
      {f.view === 'events' ? <EventLettersPanel /> : <IssuedLetters />}
    </Stack>
  );
}

function IssuedLetters() {
  // The search is in the URL (`search`), written a moment after typing stops; so are the filters.
  const [f, setFilters] = useUrlFilters({ search: '', from: '', to: '', type: '', kind: '', templateId: '', issuedBy: '' });
  const [search, setSearch] = useState(f.search);
  const term = f.search.trim();
  useEffect(() => {
    const t = setTimeout(() => {
      if (search.trim() !== term) setFilters({ search: search.trim() });
    }, 300);
    return () => clearTimeout(t);
  }, [search]); // eslint-disable-line react-hooks/exhaustive-deps
  const query = { q: term, from: f.from, to: f.to, type: f.type, kind: f.kind, templateId: f.templateId, issuedBy: f.issuedBy };
  const key = JSON.stringify(query);
  const q = useQuery(() => docsApi.letters(query), [key]);
  const tpls = useQuery(() => docsApi.templates(), []);
  const [issuing, setIssuing] = useState(false);
  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="wrap">
        <TextInput
          leftSection={<IconSearch {...ICON} />}
          data-list-search
          aria-keyshortcuts="/"
          placeholder="Search by reference, employee or letter"
          aria-label="Search letters"
          value={search}
          onChange={(e) => setSearch(e.currentTarget.value)}
          w={{ base: '100%', sm: 340 }}
        />
        <Button leftSection={<IconFilePlus {...ICON} />} onClick={() => setIssuing(true)}>
          Issue a letter
        </Button>
      </Group>
      <Group gap="sm" align="flex-end" wrap="wrap">
        <DateField label="Issued from" value={f.from || null} onChange={(v) => setFilters({ from: v ?? '' })} w={170} />
        <DateField label="To" value={f.to || null} onChange={(v) => setFilters({ to: v ?? '' })} w={170} />
        <Select
          label="Type"
          placeholder="All letters"
          clearable
          w={160}
          data={LETTER_TYPES}
          value={f.type || null}
          onChange={(v) => setFilters({ type: v ?? '' })}
        />
        <Select
          label="Event"
          placeholder="All events"
          clearable
          w={190}
          data={EVENT_KINDS}
          value={f.kind || null}
          onChange={(v) => setFilters({ kind: v ?? '' })}
        />
        <Select
          label="Template"
          placeholder="All templates"
          clearable
          searchable
          w={200}
          data={(tpls.data?.templates ?? []).map((t) => ({ value: t.id, label: t.name }))}
          value={f.templateId || null}
          onChange={(v) => setFilters({ templateId: v ?? '' })}
        />
        <Select
          label="Issued by"
          placeholder="Anyone"
          clearable
          searchable
          w={180}
          data={(q.data?.issuers ?? []).map((u) => ({ value: u.id, label: u.name }))}
          value={f.issuedBy || null}
          onChange={(v) => setFilters({ issuedBy: v ?? '' })}
        />
      </Group>
      <LetterTable
        letters={q.data?.letters ?? []}
        loading={q.loading}
        error={q.error}
        hr
        showEmployee
        onChanged={() => {
          void q.reload();
        }}
      />
      <IssueLetterDrawer
        opened={issuing}
        onClose={() => setIssuing(false)}
        onIssued={() => {
          void q.reload();
        }}
      />
    </Stack>
  );
}

// ---------------------------------------------------------------- templates
function SignatoryCard() {
  const q = useQuery(() => docsApi.letterSettings(), []);
  const [f, setF] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (q.data)
      setF({
        signatoryName: q.data.settings.signatoryName ?? '',
        signatoryTitle: q.data.settings.signatoryTitle ?? '',
        refPrefix: q.data.settings.refPrefix,
        printLetterhead: q.data.settings.printLetterhead !== false,
        topMargin: q.data.settings.topMargin ?? 0,
        companyEmail: q.data.settings.companyEmail ?? '',
        companyPhone: q.data.settings.companyPhone ?? '',
        companyWebsite: q.data.settings.companyWebsite ?? '',
      });
  }, [q.data]);
  if (q.error) return <ErrorState title="Could not load the letter settings" error={q.error} onRetry={() => void q.reload()} />;
  if (!f) return <LoadingState label="Loading the letter settings" lines={2} />;
  const save = async () => {
    setBusy(true);
    try {
      await docsApi.saveLetterSettings({
        signatoryName: f.signatoryName.trim() || null,
        signatoryTitle: f.signatoryTitle.trim() || null,
        refPrefix: f.refPrefix.trim(),
        printLetterhead: f.printLetterhead,
        topMargin: f.printLetterhead ? 0 : Number(f.topMargin) || 0,
        companyEmail: f.companyEmail.trim() || null,
        companyPhone: f.companyPhone.trim() || null,
        companyWebsite: f.companyWebsite.trim() || null,
      });
      toast.ok('Letter settings saved.');
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Paper withBorder radius="lg" p="md">
      <Text fw={600} mb={4}>
        Letterhead and signature
      </Text>
      <Text size="xs" c="dimmed" mb="sm">
        Letters use the company name, address and logo from Settings, Company & rules. References read like {f.refPrefix || 'HR'}/2083/0001
        and restart every BS year.
      </Text>
      <SimpleGrid cols={{ base: 1, sm: 4 }} spacing="sm">
        <TextInput
          label="Signed by"
          value={f.signatoryName}
          maxLength={80}
          onChange={(e) => setF({ ...f, signatoryName: e.currentTarget.value })}
          placeholder="e.g. Sita Sharma"
        />
        <TextInput
          label="Title"
          value={f.signatoryTitle}
          maxLength={80}
          onChange={(e) => setF({ ...f, signatoryTitle: e.currentTarget.value })}
          placeholder="e.g. HR Manager"
        />
        <TextInput
          label="Reference prefix"
          value={f.refPrefix}
          maxLength={20}
          onChange={(e) => setF({ ...f, refPrefix: e.currentTarget.value })}
          placeholder="e.g. CV/HR"
        />
        <div />
        <TextInput
          label="Company e-mail"
          value={f.companyEmail}
          maxLength={120}
          onChange={(e) => setF({ ...f, companyEmail: e.currentTarget.value })}
          placeholder="e.g. hr@company.com"
        />
        <TextInput
          label="Company phone"
          value={f.companyPhone}
          maxLength={40}
          onChange={(e) => setF({ ...f, companyPhone: e.currentTarget.value })}
        />
        <TextInput
          label="Company website"
          value={f.companyWebsite}
          maxLength={120}
          onChange={(e) => setF({ ...f, companyWebsite: e.currentTarget.value })}
        />
        <div />
      </SimpleGrid>
      <Group mt="sm" gap="lg" align="flex-end" justify="space-between">
        <Group gap="lg" align="flex-end">
          <Switch
            label="Print the letterhead"
            description="Turn off for paper with a printed header"
            checked={f.printLetterhead}
            onChange={(e) => setF({ ...f, printLetterhead: e.currentTarget.checked })}
          />
          {!f.printLetterhead ? (
            <NumberInput
              label="Top margin (px)"
              description="Room left for the printed header"
              min={0}
              max={400}
              clampBehavior="strict"
              allowDecimal={false}
              w={200}
              value={f.topMargin}
              onChange={(v) => setF({ ...f, topMargin: Number(v) || 0 })}
            />
          ) : null}
        </Group>
        <Button loading={busy} disabled={!/^[A-Za-z0-9/_-]{1,20}$/.test(f.refPrefix.trim())} onClick={save}>
          Save
        </Button>
      </Group>
    </Paper>
  );
}

/** A template's format, page, event and inputs as the API takes them. */
const templateShape = (form) => ({
  bodyFormat: form.bodyFormat,
  pageSize: form.pageSize,
  orientation: form.orientation,
  margins: form.margins,
  careerKind: form.careerKind || null,
  inputs: cleanInputs(form.inputs),
});

function TemplateEditor({ form, setForm, onClose, onSaved }) {
  const ph = useQuery(() => docsApi.placeholders(), []);
  const [emp, setEmp] = useState(null);
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const bodyRef = useRef(null);
  const richRef = useRef(null);
  const html = form.bodyFormat === 'html';
  const shape = JSON.stringify(templateShape(form));

  useEffect(() => {
    if (!emp || !form.subject.trim() || !form.body.trim()) {
      setPreview(null);
      return;
    }
    let alive = true;
    const t = setTimeout(async () => {
      try {
        const r = await docsApi.preview({
          employeeId: emp,
          subject: form.subject,
          body: form.body,
          purpose: 'the stated purpose',
          addressedTo: 'The Recipient',
          ...JSON.parse(shape),
        });
        if (alive) setPreview(r);
      } catch {
        if (alive) setPreview(null);
      }
    }, 400);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [emp, form.subject, form.body, shape]);

  const insert = (key) => {
    const token = `{{${key}}}`;
    if (html) {
      if (richRef.current) richRef.current.insert(token);
      else setForm({ ...form, body: form.body + token });
      return;
    }
    const el = bodyRef.current;
    if (!el) {
      setForm({ ...form, body: form.body + token });
      return;
    }
    const s = el.selectionStart ?? form.body.length;
    const e = el.selectionEnd ?? s;
    const next = form.body.slice(0, s) + token + form.body.slice(e);
    setForm({ ...form, body: next });
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(s + token.length, s + token.length);
    });
  };

  const save = async () => {
    setBusy(true);
    try {
      const body = {
        name: form.name.trim(),
        subject: form.subject.trim(),
        body: form.body,
        requestable: form.requestable,
        visibleToEmployee: form.visibleToEmployee,
        ...templateShape(form),
      };
      if (form.id) await docsApi.updateTemplate(form.id, { ...body, active: form.active });
      else await docsApi.createTemplate({ code: form.code.trim(), ...body });
      toast.ok('Template saved.');
      onSaved();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Stack gap="md">
      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="lg">
        <Stack gap="sm">
          <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
            <TextInput
              label="Name"
              required
              value={form.name}
              maxLength={80}
              onChange={(e) => setForm({ ...form, name: e.currentTarget.value })}
            />
            <TextInput
              label="Code"
              required
              value={form.code}
              disabled={!!form.id}
              maxLength={40}
              description="Lowercase, digits and _"
              onChange={(e) => setForm({ ...form, code: e.currentTarget.value.toLowerCase().replace(/[^a-z0-9_]/g, '_') })}
            />
          </SimpleGrid>
          <TextInput
            label="Subject line"
            required
            value={form.subject}
            maxLength={160}
            onChange={(e) => setForm({ ...form, subject: e.currentTarget.value })}
          />
          <Select
            label="Letter for an event"
            description="One template per event. Its event details come from the event the letter is issued for."
            placeholder="None"
            clearable
            data={EVENT_KINDS}
            value={form.careerKind ?? null}
            onChange={(v) => setForm({ ...form, careerKind: v })}
          />
          {html ? (
            <RichTextEditor
              ref={richRef}
              label="Letter text"
              value={form.body}
              minHeight={320}
              onChange={(v) => setForm({ ...form, body: v })}
            />
          ) : (
            <>
              <Textarea
                ref={bodyRef}
                label="Letter text"
                required
                autosize
                minRows={14}
                maxRows={26}
                value={form.body}
                maxLength={20000}
                styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)', fontSize: 12.5, lineHeight: 1.6 } }}
                description="Blank line = new paragraph. Lines starting with - become a list. **text** is bold."
                onChange={(e) => setForm({ ...form, body: e.currentTarget.value })}
              />
              <Group justify="flex-start">
                <Button
                  size="compact-sm"
                  variant="subtle"
                  onClick={() => setForm({ ...form, bodyFormat: 'html', body: textToHtml(form.body) })}
                >
                  Switch to formatted text
                </Button>
              </Group>
            </>
          )}
          <PlaceholderPanel groups={withInputs(ph.data?.groups, form.inputs)} onInsert={insert} />
          <PageFields form={form} setForm={setForm} />
          <InputsTable inputs={form.inputs} onChange={(inputs) => setForm({ ...form, inputs })} />
          <Group gap="lg">
            <Switch
              label="Employees can request it"
              checked={form.requestable}
              onChange={(e) => setForm({ ...form, requestable: e.currentTarget.checked })}
            />
            <Switch
              label="Employee sees issued letters"
              checked={form.visibleToEmployee}
              onChange={(e) => setForm({ ...form, visibleToEmployee: e.currentTarget.checked })}
            />
            {form.id ? (
              <Switch label="Active" checked={form.active} onChange={(e) => setForm({ ...form, active: e.currentTarget.checked })} />
            ) : null}
          </Group>
        </Stack>
        <Stack gap="sm">
          <EmployeePicker label="Preview for" value={emp} onChange={(v) => setEmp(v)} status="all" />
          {preview?.unknown.length ? (
            <Alert color="red" variant="light" title="Unknown placeholders">
              {preview.unknown.join(', ')} will not save. Use the details on the left, or add an input.
            </Alert>
          ) : null}
          {preview?.missing.length ? (
            <Text size="xs" c="var(--hj-warning-text)">
              Missing for this employee: {preview.missing.join(', ')}
            </Text>
          ) : null}
          {preview ? (
            <LetterFrame html={preview.html} height={620} />
          ) : (
            <EmptyState compact title="Live preview" hint="Choose an employee to see the letter exactly as it will print." />
          )}
        </Stack>
      </SimpleGrid>
      <Group justify="flex-end">
        <Button variant="default" onClick={onClose}>
          Cancel
        </Button>
        <Button
          loading={busy}
          disabled={!form.name.trim() || !form.subject.trim() || !form.body.trim() || (!form.id && !/^[a-z0-9_]{2,40}$/.test(form.code))}
          onClick={save}
        >
          Save template
        </Button>
      </Group>
    </Stack>
  );
}

function TemplatesSection() {
  const q = useQuery(() => docsApi.templates(), []);
  const [form, setForm] = useState(null);
  const open = (t) =>
    setForm(
      t
        ? {
            id: t.id,
            code: t.code,
            name: t.name,
            subject: t.subject,
            body: t.body ?? '',
            requestable: !!t.requestable,
            visibleToEmployee: t.visible_to_employee !== false,
            active: t.active !== false,
            builtin: !!t.is_builtin,
            bodyFormat: t.body_format ?? 'text',
            pageSize: t.page_size ?? 'A4',
            orientation: t.orientation ?? 'portrait',
            margins: t.margins ?? DEFAULT_MARGINS,
            careerKind: t.career_kind ?? null,
            inputs: (t.inputs ?? []).map((i) => ({ ...i, saved: true })),
          }
        : {
            code: '',
            name: '',
            subject: '',
            body: '<p>Dear {{employee.title}} {{employee.name}},</p><p><br></p>',
            requestable: false,
            visibleToEmployee: true,
            active: true,
            builtin: false,
            bodyFormat: 'html',
            pageSize: 'A4',
            orientation: 'portrait',
            margins: DEFAULT_MARGINS,
            careerKind: null,
            inputs: [],
          },
    );
  const eventLabel = (k) => EVENT_KINDS.find((e) => e.value === k)?.label ?? k;
  return (
    <Stack gap="md">
      <SignatoryCard />
      <CustomPlaceholdersCard />
      <Group justify="flex-end">
        <Button leftSection={<IconPlus {...ICON} />} onClick={() => open()}>
          New template
        </Button>
      </Group>
      <DataTable
        rows={q.data?.templates ?? []}
        rowKey={(t) => t.id}
        loading={q.loading}
        error={q.error}
        onRowClick={(t) => open(t)}
        emptyTitle="No templates"
        emptyHint="Create a template for the letters you issue most."
        columns={[
          {
            key: 'name',
            header: 'Template',
            render: (t) => (
              <div>
                <Text size="sm" fw={500} c={t.active === false ? 'dimmed' : 'inherit'}>
                  {t.name}
                </Text>
                <Text size="xs" c="dimmed" ff="monospace">
                  {t.code}
                </Text>
              </div>
            ),
          },
          { key: 'subject', header: 'Subject', render: (t) => <Text size="sm">{t.subject}</Text> },
          {
            key: 'flags',
            header: '',
            render: (t) => (
              <Group gap={4}>
                {t.career_kind ? <CategoryBadge size="sm">{`${eventLabel(t.career_kind)} letter`}</CategoryBadge> : null}
                {t.requestable ? <CategoryBadge size="sm">Requestable</CategoryBadge> : null}
                {t.is_builtin ? <CategoryBadge size="sm">Built in</CategoryBadge> : null}
                {t.active === false ? (
                  <StatusPill tone="neutral" size="sm">
                    Inactive
                  </StatusPill>
                ) : null}
              </Group>
            ),
          },
          { key: 'upd', header: 'Updated', render: (t) => <Text size="sm">{fmtDate(nptDateOf(t.updated_at ?? null))}</Text> },
        ]}
      />
      <Drawer
        opened={!!form}
        onClose={() => setForm(null)}
        size="min(1040px, 94vw)"
        title={<Text fw={600}>{form?.id ? `Edit ${form.name}` : 'New letter template'}</Text>}
      >
        {form ? (
          <TemplateEditor
            form={form}
            setForm={setForm}
            onClose={() => setForm(null)}
            onSaved={() => {
              void q.reload();
            }}
          />
        ) : null}
      </Drawer>
    </Stack>
  );
}

// ---------------------------------------------------------------- policies
function PoliciesSection() {
  const [showArchived, setShowArchived] = useState(false);
  // Organization resources (EV-27): stage, category and access group filters.
  const [filters, setFilters] = useState({ stage: null, categoryId: null, accessGroupId: null });
  const shown = Object.fromEntries(Object.entries(filters).filter(([, v]) => v));
  const q = useQuery(() => docsApi.policies(showArchived, shown), [showArchived, filters.stage, filters.categoryId, filters.accessGroupId]);
  const lists = useQuery(() => docsApi.resourceLists(), []);
  const branches = useQuery(() => settingsApi.branches(), []);
  const units = useQuery(() => settingsApi.orgUnits(), []);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [acksFor, setAcksFor] = useState(null);
  const [archiving, setArchiving] = useState(null);
  const [managing, setManaging] = useState(false);
  const [reading, setReading] = useState(null);
  const page = useQuery(() => (reading ? docsApi.policy(reading.id) : Promise.resolve(null)), [reading?.id]);
  const acks = useQuery(() => (acksFor ? docsApi.policyAcks(acksFor.id) : Promise.resolve({ employees: [] })), [acksFor?.id]);
  const pick = (key) => (lists.data?.[key] ?? []).map((x) => ({ value: x.id, label: x.name }));

  const publish = async (stage) => {
    if (form.kind === 'file' ? !form.file : !form.body.trim()) return;
    setBusy(true);
    try {
      await docsApi.publishPolicy({
        title: form.title.trim(),
        description: form.description.trim() || null,
        kind: form.kind,
        ...(form.kind === 'file' ? { fileId: form.file.id } : { body: form.body }),
        stage,
        audience: form.audience,
        audienceIds: form.audience === 'all' || form.audience === 'group' ? [] : form.audienceIds,
        accessGroupId: form.audience === 'group' ? form.accessGroupId : null,
        categoryId: form.categoryId ?? null,
        ackTemplateId: form.requiresAck ? (form.ackTemplateId ?? null) : null,
        onboarding: form.onboarding,
        requiresAck: form.requiresAck,
      });
      toast.ok(
        stage === 'draft' ? 'Saved as a draft. Employees do not see it yet.' : 'Published. Everyone it applies to has been notified.',
      );
      setForm(null);
      await q.reload();
      await lists.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const publishDraft = async (p) => {
    try {
      await docsApi.updatePolicy(p.id, { stage: 'published' });
      toast.ok('Published. Everyone it applies to has been notified.');
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const remind = async (p) => {
    try {
      const r = await docsApi.remindPolicy(p.id);
      toast.ok(r.sent ? `Reminder sent to ${r.sent} ${r.sent === 1 ? 'person' : 'people'}.` : 'Everyone has acknowledged it.');
      await acks.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const audienceLabel = (p) => {
    if (!p.audience || p.audience === 'all') return 'Everyone';
    if (p.audience === 'group') return p.access_group_name ?? 'Access group';
    const names = (p.audience_ids ?? [])
      .map(
        (id) =>
          (p.audience === 'branch'
            ? branches.data?.branches.find((b) => b.id === id)?.name_en
            : units.data?.orgUnits.find((u) => u.id === id)?.name_en) ?? '',
      )
      .filter(Boolean);
    return names.join(', ') || (p.audience === 'branch' ? 'Selected branches' : 'Selected departments');
  };
  const options =
    form?.audience === 'branch'
      ? (branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))
      : (units.data?.orgUnits ?? []).map((u) => ({ value: u.id, label: u.name_en }));

  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="wrap">
        <Group gap="sm" wrap="wrap">
          <Select
            aria-label="Stage"
            placeholder="Any stage"
            clearable
            value={filters.stage}
            onChange={(v) => setFilters({ ...filters, stage: v })}
            data={[
              { value: 'draft', label: 'Draft' },
              { value: 'published', label: 'Published' },
            ]}
            w={140}
          />
          <Select
            aria-label="Category"
            placeholder="All categories"
            clearable
            value={filters.categoryId}
            onChange={(v) => setFilters({ ...filters, categoryId: v })}
            data={pick('categories')}
            w={180}
          />
          <Select
            aria-label="Access group"
            placeholder="All access groups"
            clearable
            value={filters.accessGroupId}
            onChange={(v) => setFilters({ ...filters, accessGroupId: v })}
            data={pick('accessGroups')}
            w={180}
          />
          <Switch label="Show archived" checked={showArchived} onChange={(e) => setShowArchived(e.currentTarget.checked)} />
        </Group>
        <Group gap="xs">
          <Button variant="default" onClick={() => setManaging(true)}>
            Lists
          </Button>
          <Button
            leftSection={<IconPlus {...ICON} />}
            onClick={() =>
              setForm({
                title: '',
                description: '',
                kind: 'file',
                file: null,
                body: '',
                audience: 'all',
                audienceIds: [],
                accessGroupId: null,
                categoryId: null,
                ackTemplateId: null,
                onboarding: false,
                requiresAck: true,
              })
            }
          >
            Add a resource
          </Button>
        </Group>
      </Group>
      <DataTable
        rows={q.data?.policies ?? []}
        rowKey={(p) => p.id}
        loading={q.loading}
        error={q.error}
        emptyTitle="No resources yet"
        emptyHint="Add the employee handbook, code of conduct or leave policy and track who has read it."
        columns={[
          {
            key: 't',
            header: 'Resource',
            render: (p) => (
              <div>
                <Group gap={6}>
                  <Text size="sm" fw={500}>
                    {p.title}
                  </Text>
                  {p.archived_at ? (
                    <StatusPill tone="neutral" size="xs">
                      Archived
                    </StatusPill>
                  ) : null}
                  {p.stage === 'draft' ? (
                    <StatusPill tone="warning" size="xs">
                      Draft
                    </StatusPill>
                  ) : null}
                </Group>
                <Text size="xs" c="dimmed">
                  {[
                    p.kind === 'page' ? 'Page' : null,
                    p.category_name,
                    audienceLabel(p),
                    p.stage === 'draft' ? 'not published' : `published ${fmtDate(nptDateOf(p.published_at))}`,
                    p.onboarding ? 'offered for onboarding' : null,
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </Text>
              </div>
            ),
          },
          {
            key: 'a',
            header: 'Acknowledged',
            render: (p) =>
              p.requires_ack ? (
                <Stack gap={4} w={160}>
                  <Text size="xs">
                    {p.acks ?? 0} of {p.audience_size ?? 0}
                  </Text>
                  <Progress size="sm" value={p.audience_size ? ((p.acks ?? 0) / p.audience_size) * 100 : 0} />
                </Stack>
              ) : (
                <Text size="xs" c="dimmed">
                  For information
                </Text>
              ),
          },
          {
            key: 'act',
            header: '',
            align: 'right',
            render: (p) => (
              <Group gap={4} justify="flex-end" wrap="nowrap">
                {p.stage === 'draft' && !p.archived_at ? (
                  <Button size="compact-sm" variant="light" onClick={() => publishDraft(p)}>
                    Publish
                  </Button>
                ) : null}
                {p.kind === 'page' ? (
                  <Button size="compact-sm" variant="subtle" onClick={() => setReading(p)}>
                    Open
                  </Button>
                ) : (
                  <Button
                    size="compact-sm"
                    variant="subtle"
                    component="a"
                    href={docsApi.policyUrl(p.id)}
                    target="_blank"
                    rel="noopener"
                    onClick={(e) => e.stopPropagation()}
                  >
                    Open
                  </Button>
                )}
                {p.requires_ack && p.stage !== 'draft' ? (
                  <Button size="compact-sm" variant="subtle" onClick={() => setAcksFor(p)}>
                    Who has read it
                  </Button>
                ) : null}
                {!p.archived_at ? (
                  <Button
                    size="compact-sm"
                    variant="subtle"
                    color="gray"
                    leftSection={<IconArchive size={14} />}
                    onClick={() => setArchiving(p)}
                  >
                    Archive
                  </Button>
                ) : null}
              </Group>
            ),
          },
        ]}
      />

      <Drawer opened={!!form} onClose={() => setForm(null)} position="right" size="lg" title={<Text fw={600}>Add a resource</Text>}>
        {form ? (
          <Stack gap="md">
            <TextInput
              label="Title"
              required
              maxLength={160}
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.currentTarget.value })}
              placeholder="e.g. Employee handbook 2083"
            />
            <Textarea
              label="Short description (optional)"
              autosize
              minRows={2}
              maxLength={2000}
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.currentTarget.value })}
            />
            <Select
              label="Category"
              placeholder="No category"
              clearable
              value={form.categoryId}
              onChange={(v) => setForm({ ...form, categoryId: v })}
              data={pick('categories')}
            />
            <SegmentedControl
              value={form.kind}
              onChange={(v) => setForm({ ...form, kind: v })}
              data={[
                { value: 'file', label: 'Attach a file' },
                { value: 'page', label: 'Write a page' },
              ]}
            />
            {form.kind === 'file' ? (
              <FileUpload
                purpose="company_document"
                value={form.file}
                onChange={(f) => setForm({ ...form, file: f, title: form.title || (f?.filename.replace(/\.[a-z]+$/i, '') ?? '') })}
                label="Choose PDF"
              />
            ) : (
              <Textarea
                label="Page"
                autosize
                minRows={8}
                maxRows={24}
                maxLength={100000}
                value={form.body}
                onChange={(e) => setForm({ ...form, body: e.currentTarget.value })}
              />
            )}
            <Select
              label="Who it applies to"
              value={form.audience}
              allowDeselect={false}
              onChange={(v) => v && setForm({ ...form, audience: v, audienceIds: [], accessGroupId: null })}
              data={[
                { value: 'all', label: 'Everyone' },
                { value: 'group', label: 'An access group' },
                { value: 'branch', label: 'Selected branches' },
                { value: 'department', label: 'Selected departments' },
              ]}
            />
            {form.audience === 'group' ? (
              <Select
                label="Access group"
                placeholder={pick('accessGroups').length ? 'Choose' : 'Add an access group under Lists first'}
                value={form.accessGroupId}
                onChange={(v) => setForm({ ...form, accessGroupId: v })}
                data={pick('accessGroups')}
              />
            ) : form.audience !== 'all' ? (
              <MultiSelect
                label={form.audience === 'branch' ? 'Branches' : 'Departments'}
                data={options}
                value={form.audienceIds}
                searchable
                onChange={(v) => setForm({ ...form, audienceIds: v })}
              />
            ) : null}
            <Switch
              label="Ask everyone to acknowledge it"
              description="Employees confirm they have read it; reminders go out weekly until they do."
              checked={form.requiresAck}
              onChange={(e) => setForm({ ...form, requiresAck: e.currentTarget.checked })}
            />
            {form.requiresAck ? (
              <Select
                label="Acknowledgement template"
                placeholder="The standard statement"
                clearable
                value={form.ackTemplateId}
                onChange={(v) => setForm({ ...form, ackTemplateId: v })}
                data={pick('ackTemplates')}
              />
            ) : null}
            <Switch
              label="Offer it for onboarding"
              description="Onboarding checklists can then add a task to read it; acknowledging it completes the task."
              checked={form.onboarding}
              onChange={(e) => setForm({ ...form, onboarding: e.currentTarget.checked })}
            />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setForm(null)}>
                Cancel
              </Button>
              {(() => {
                const incomplete =
                  !form.title.trim() ||
                  (form.kind === 'file' ? !form.file : !form.body.trim()) ||
                  (form.audience === 'group' ? !form.accessGroupId : form.audience !== 'all' && !form.audienceIds.length);
                return (
                  <>
                    <Button variant="default" loading={busy} disabled={incomplete} onClick={() => publish('draft')}>
                      Save as draft
                    </Button>
                    <Button loading={busy} disabled={incomplete} onClick={() => publish('published')}>
                      Publish
                    </Button>
                  </>
                );
              })()}
            </Group>
          </Stack>
        ) : null}
      </Drawer>

      <ResourceListsDrawer opened={managing} onClose={() => setManaging(false)} lists={lists} units={units.data?.orgUnits} />

      <Modal opened={!!reading} onClose={() => setReading(null)} title={reading?.title ?? ''} size="xl" centered>
        <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
          {page.data?.policy?.body ?? 'Loading…'}
        </Text>
      </Modal>

      <Drawer opened={!!acksFor} onClose={() => setAcksFor(null)} position="right" size="md" title={<Text fw={600}>{acksFor?.title}</Text>}>
        <Stack gap="md">
          <Group justify="space-between">
            <Text size="sm" c="dimmed">
              {(acks.data?.employees ?? []).filter((e) => e.acknowledged_at).length} of {(acks.data?.employees ?? []).length} have
              acknowledged.
            </Text>
            {acksFor && !acksFor.archived_at ? (
              <Button size="xs" variant="light" leftSection={<IconBell size={14} />} onClick={() => remind(acksFor)}>
                Remind the rest
              </Button>
            ) : null}
          </Group>
          <DataTable
            rows={acks.data?.employees ?? []}
            rowKey={(e) => e.employee_id}
            loading={acks.loading}
            emptyTitle="Nobody in the audience"
            columns={[
              {
                key: 'n',
                header: 'Employee',
                render: (e) => (
                  <div>
                    <Text size="sm">{e.name_en}</Text>
                    <Text size="xs" c="dimmed">
                      {e.emp_code}
                    </Text>
                  </div>
                ),
              },
              {
                key: 'a',
                header: 'Status',
                render: (e) =>
                  e.acknowledged_at ? (
                    <StatusPill tone="success" size="sm">
                      Read {fmtDate(nptDateOf(e.acknowledged_at))}
                    </StatusPill>
                  ) : (
                    <Text size="xs" c="dimmed">
                      Not yet{e.last_reminded_at ? `, reminded ${fmtDate(nptDateOf(e.last_reminded_at))}` : ''}
                    </Text>
                  ),
              },
            ]}
          />
        </Stack>
      </Drawer>

      <ConfirmDialog
        opened={!!archiving}
        title="Archive resource?"
        confirmLabel="Archive"
        color="gray"
        message={archiving ? `${archiving.title} will be hidden from employees and reminders stop. Acknowledgements are kept.` : ''}
        onConfirm={async () => {
          if (!archiving) return;
          try {
            await docsApi.updatePolicy(archiving.id, { archived: true });
            toast.ok('Archived.');
            await q.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
        onClose={() => setArchiving(null)}
      />
    </Stack>
  );
}

// ---------------------------------------------------------------- categories
function CategoriesSection() {
  const q = useQuery(() => docsApi.categories(), []);
  const [adding, setAdding] = useState(null);
  const toggle = async (c, key, value) => {
    try {
      await docsApi.updateCategory(c.id, { [key]: value });
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const add = async () => {
    if (!adding) return;
    try {
      await docsApi.createCategory(adding);
      toast.ok('Document type added.');
      setAdding(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Stack gap="md">
      <Group justify="flex-end">
        <Button
          leftSection={<IconPlus {...ICON} />}
          onClick={() =>
            setAdding({ name: '', code: '', employeeCanUpload: true, expiryRequired: false, visibleToEmployee: true, required: false })
          }
        >
          New document type
        </Button>
      </Group>
      <DataTable
        rows={q.data?.categories ?? []}
        rowKey={(c) => c.id}
        loading={q.loading}
        error={q.error}
        columns={[
          {
            key: 'n',
            header: 'Document type',
            render: (c) => (
              <div>
                <Text size="sm" fw={500} c={c.active ? 'inherit' : 'dimmed'}>
                  {c.name}
                </Text>
                <Text size="xs" c="dimmed" ff="monospace">
                  {c.code}
                </Text>
              </div>
            ),
          },
          {
            key: 'u',
            header: 'Employees upload',
            render: (c) => (
              <Switch
                size="sm"
                checked={c.employee_can_upload}
                onChange={(e) => toggle(c, 'employeeCanUpload', e.currentTarget.checked)}
                aria-label="Employees can upload"
              />
            ),
          },
          {
            key: 'r',
            header: 'Required',
            // Everyone must have one on file: a column of the Document checklist report, and asked for at onboarding.
            render: (c) => (
              <Switch
                size="sm"
                checked={!!c.required}
                onChange={(e) => toggle(c, 'required', e.currentTarget.checked)}
                aria-label={`Every employee needs ${c.name}`}
              />
            ),
          },
          {
            key: 'e',
            header: 'Expiry date required',
            render: (c) => (
              <Switch
                size="sm"
                checked={c.expiry_required}
                onChange={(e) => toggle(c, 'expiryRequired', e.currentTarget.checked)}
                aria-label="Expiry required"
              />
            ),
          },
          {
            key: 'v',
            header: 'Visible to employee',
            render: (c) => (
              <Switch
                size="sm"
                checked={c.visible_to_employee}
                onChange={(e) => toggle(c, 'visibleToEmployee', e.currentTarget.checked)}
                aria-label="Visible to employee"
              />
            ),
          },
          {
            key: 'a',
            header: 'In use',
            render: (c) => (
              <Switch size="sm" checked={c.active} onChange={(e) => toggle(c, 'active', e.currentTarget.checked)} aria-label="Active" />
            ),
          },
        ]}
      />
      <Drawer opened={!!adding} onClose={() => setAdding(null)} position="right" size="sm" title={<Text fw={600}>New document type</Text>}>
        {adding ? (
          <Stack gap="md">
            <TextInput
              label="Name"
              required
              maxLength={80}
              value={adding.name}
              onChange={(e) => {
                const name = e.currentTarget.value;
                setAdding({ ...adding, name, code: adding.code && adding.code !== slug(adding.name) ? adding.code : slug(name) });
              }}
              placeholder="e.g. Work permit"
            />
            <TextInput
              label="Code"
              required
              maxLength={40}
              value={adding.code}
              onChange={(e) => setAdding({ ...adding, code: slug(e.currentTarget.value) })}
            />
            <Switch
              label="Employees can upload it"
              checked={adding.employeeCanUpload}
              onChange={(e) => setAdding({ ...adding, employeeCanUpload: e.currentTarget.checked })}
            />
            <Switch
              label="Every employee must have one"
              checked={adding.required}
              onChange={(e) => setAdding({ ...adding, required: e.currentTarget.checked })}
            />
            <Switch
              label="Needs an expiry date"
              checked={adding.expiryRequired}
              onChange={(e) => setAdding({ ...adding, expiryRequired: e.currentTarget.checked })}
            />
            <Switch
              label="Visible to the employee"
              checked={adding.visibleToEmployee}
              onChange={(e) => setAdding({ ...adding, visibleToEmployee: e.currentTarget.checked })}
            />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setAdding(null)}>
                Cancel
              </Button>
              <Button disabled={!adding.name.trim() || !/^[a-z0-9_]{2,40}$/.test(adding.code)} onClick={add}>
                Add
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
    </Stack>
  );
}
const slug = (s) =>
  s
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 40);

/** Employees → Documents & letters: verification queue, letters, templates, company policies and document types. */
const SECTIONS = ['review', 'letters', 'templates', 'policies', 'licences', 'categories'];

export default function DocumentsAdminPage() {
  const [f, setFilters] = useUrlFilters({ section: 'review' });
  const section = SECTIONS.includes(f.section) ? f.section : 'review';
  const setSection = (v) => setFilters({ section: v });
  const views = useMemo(
    () => ({
      review: <ReviewSection />,
      letters: <LettersSection />,
      templates: <TemplatesSection />,
      policies: <PoliciesSection />,
      licences: <LicencesSection />,
      categories: <CategoriesSection />,
    }),
    [],
  );
  return (
    <Stack gap="lg">
      <PageHeader
        title="Documents & letters"
        subtitle="Check uploaded documents, issue letters from templates with reference numbers, and publish policies employees must acknowledge."
        actions={
          <Button variant="default" leftSection={<IconPrinter {...ICON} />} onClick={() => setSection('letters')}>
            Letters register
          </Button>
        }
      />
      <ScrollArea type="never">
        <SegmentedControl
          value={section}
          onChange={(v) => setSection(v)}
          data={[
            { value: 'review', label: 'To review' },
            { value: 'letters', label: 'Letters' },
            { value: 'templates', label: 'Templates' },
            { value: 'policies', label: 'Resources' },
            { value: 'licences', label: 'Licences' },
            { value: 'categories', label: 'Document types' },
          ]}
        />
      </ScrollArea>
      {views[section]}
    </Stack>
  );
}
