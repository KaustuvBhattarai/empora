import { Anchor, Button, Checkbox, FileButton, Group, Select, SimpleGrid, Stack, Text, TextInput } from '@mantine/core';
import { IconPaperclip } from '@tabler/icons-react';
import { Fragment, useState } from 'react';
import { documents } from '../../api/documents';
import { FILE_ACCEPT, uploadFile } from '../../api/files';
import { fmtAd } from '../../lib/format';
import { ID_SCANS, idRows, VEHICLES } from '../../lib/idDocuments';
import { districtOptions, withCurrent } from '../../lib/personalInfo';
import { toast } from '../../lib/toast';
import { DateField } from '../BsDatePicker';
import { Field } from '../Kpi';

/** "Open scan" for an ID's document. */
function ScanLink({ docId }) {
  if (!docId) return null;
  return (
    <Anchor href={documents.fileUrl(docId)} target="_blank" rel="noreferrer" size="xs">
      <Group gap={4} component="span" wrap="nowrap" style={{ display: 'inline-flex' }}>
        <IconPaperclip size={12} stroke={1.6} />
        Open scan
      </Group>
    </Anchor>
  );
}

/** The IDs section read-only: each ID as a row with its number, dates and scan (docs/rigo-parity CH-12). */
export function IdsView({ ids }) {
  const rows = idRows(ids, fmtAd);
  return (
    <Stack gap="md">
      <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="md">
        {rows.map((r) => (
          <Field key={r.key} label={r.label}>
            {r.number || r.docId ? (
              <Stack gap={2}>
                <Text size="sm">{r.number ?? '—'}</Text>
                {r.detail ? (
                  <Text size="xs" c="dimmed">
                    {r.detail}
                  </Text>
                ) : null}
                <ScanLink docId={r.docId} />
              </Stack>
            ) : (
              '—'
            )}
          </Field>
        ))}
      </SimpleGrid>
      <SimpleGrid cols={{ base: 1, xs: 2, md: 4 }} spacing="md">
        <Field label="PAN">{ids.pan ?? '—'}</Field>
        <Field label="SSF ID">{ids.ssfId ?? '—'}</Field>
        <Field label="CIT ID">{ids.citId ?? '—'}</Field>
        <Field label="PF number">{ids.pfId ?? '—'}</Field>
      </SimpleGrid>
    </Stack>
  );
}

let categoriesCache = null;
function categories() {
  if (!categoriesCache)
    categoriesCache = documents
      .categories()
      .then((r) => r.categories)
      .catch((e) => {
        categoriesCache = null;
        throw e;
      });
  return categoriesCache;
}

/**
 * An ID's scan: open the saved one, or upload a file. The upload is filed straight away as one of the person's
 * documents (a new version of the old scan when there is one) and the form keeps its document id.
 */
function ScanField({ employeeId, scan, docId, expiry, onChange }) {
  const [busy, setBusy] = useState(false);
  const pick = async (f) => {
    if (!f) return;
    setBusy(true);
    try {
      const cat = (await categories()).find((c) => c.code === scan.code);
      if (!cat) throw new Error(`There is no "${scan.title}" document type. Add it under Documents, Document types.`);
      if (cat.expiry_required && !expiry) throw new Error('Enter the expiry date before uploading the scan.');
      const file = await uploadFile(f, 'employee_document');
      const r = await documents.add(employeeId, {
        categoryId: cat.id,
        title: scan.title,
        fileId: file.id,
        ...(expiry ? { expiryDate: expiry } : {}),
        ...(docId ? { replacesId: docId } : {}),
      });
      onChange(r.id);
      toast.ok('Scan saved to the documents.');
    } catch (e) {
      toast.err(e, 'Upload failed');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Group gap="sm">
      <ScanLink docId={docId} />
      <FileButton accept={FILE_ACCEPT} onChange={pick}>
        {(props) => (
          <Button {...props} variant="default" size="xs" loading={busy} leftSection={<IconPaperclip size={14} stroke={1.6} />}>
            {docId ? 'Replace scan' : 'Upload scan'}
          </Button>
        )}
      </FileButton>
    </Group>
  );
}

function Heading({ children }) {
  return (
    <Text size="sm" fw={600} mt="xs">
      {children}
    </Text>
  );
}

const EVERY_FIELD = () => true;

/** Fields side by side, as many columns as are shown (a picked form shows only some). */
function Row({ cols, children }) {
  const shown = children.filter(Boolean);
  if (!shown.length) return null;
  return (
    <SimpleGrid cols={{ base: 1, xs: Math.min(cols, shown.length) }} spacing="xs">
      {shown.map((node, i) => (
        <Fragment key={i}>{node}</Fragment>
      ))}
    </SimpleGrid>
  );
}

/**
 * The IDs section form, as Rigo's Citizenship, National ID, Driving licence and Passport forms. `pick(key)` keeps only
 * some fields (self-onboarding shows the required ones first): a field goes with the key of its group (the licence's
 * issue date with its expiry, the passport's issuing district with its number). Scans are uploaded on the record only
 * (with `employeeId`).
 */
export function IdsForm({ value, onChange, masked, employeeId, divs, pick = EVERY_FIELD }) {
  const set = (k, x) => onChange({ ...value, [k]: x });
  const s = (k) => value[k] ?? '';
  const keep = (k) => (masked?.[k] ? { description: `Leave blank to keep ${masked[k]}` } : {});
  const districts = (current) => withCurrent(districtOptions(divs), current);
  const f = (k, node) => (pick(k) ? node : null);
  const scan = (key, ...keys) =>
    employeeId && keys.some(pick) ? (
      <ScanField
        employeeId={employeeId}
        scan={ID_SCANS[key]}
        docId={value[ID_SCANS[key].key] ?? null}
        expiry={ID_SCANS[key].expiry ? value[ID_SCANS[key].expiry] || null : null}
        onChange={(id) => set(ID_SCANS[key].key, id)}
      />
    ) : null;
  const group = (title, keys, body) => (keys.some(pick) ? [<Heading key={`h-${title}`}>{title}</Heading>, ...body] : []);
  const parts = [
    ...group(
      'Citizenship',
      ['citizenshipNo', 'citizenshipDistrict', 'citizenshipIssuedOn'],
      [
        f(
          'citizenshipNo',
          <TextInput
            key="citizenshipNo"
            label="Citizenship number"
            value={s('citizenshipNo')}
            onChange={(e) => set('citizenshipNo', e.currentTarget.value)}
            {...keep('citizenshipNo')}
            autoComplete="off"
          />,
        ),
        <Row key="citizenship-issue" cols={2}>
          {[
            f(
              'citizenshipDistrict',
              <Select
                key="d"
                label="Issuing district"
                searchable
                clearable
                data={districts(value.citizenshipDistrict)}
                value={value.citizenshipDistrict || null}
                onChange={(x) => set('citizenshipDistrict', x)}
              />,
            ),
            f(
              'citizenshipIssuedOn',
              <DateField
                key="o"
                label="Date issued"
                value={s('citizenshipIssuedOn') || null}
                onChange={(x) => set('citizenshipIssuedOn', x)}
              />,
            ),
          ]}
        </Row>,
        <Fragment key="citizenship-scan">{scan('citizenship', 'citizenshipNo', 'citizenshipDistrict', 'citizenshipIssuedOn')}</Fragment>,
      ],
    ),
    ...group(
      'National ID',
      ['nationalId'],
      [
        <TextInput
          key="nationalId"
          label="National ID number (NIN)"
          value={s('nationalId')}
          onChange={(e) => set('nationalId', e.currentTarget.value)}
          {...keep('nationalId')}
          autoComplete="off"
        />,
        <Fragment key="nationalId-scan">{scan('nationalId', 'nationalId')}</Fragment>,
      ],
    ),
    ...group(
      'Driving licence',
      ['licenceNo', 'licenceCategory', 'licenceExpiry'],
      [
        f(
          'licenceNo',
          <TextInput
            key="licenceNo"
            label="Licence number"
            value={s('licenceNo')}
            onChange={(e) => set('licenceNo', e.currentTarget.value)}
            {...keep('licenceNo')}
            autoComplete="off"
          />,
        ),
        f(
          'licenceCategory',
          <Checkbox.Group
            key="licenceCategories"
            label="Vehicle category"
            value={value.licenceCategories ?? []}
            onChange={(x) => set('licenceCategories', x)}
          >
            <SimpleGrid cols={{ base: 2, xs: 4 }} spacing="xs" mt={6}>
              {VEHICLES.map((v) => (
                <Checkbox key={v.value} value={v.value} label={v.label} />
              ))}
            </SimpleGrid>
          </Checkbox.Group>,
        ),
        f(
          'licenceExpiry',
          <SimpleGrid key="licence-dates" cols={{ base: 1, xs: 2 }} spacing="xs">
            <DateField label="Date issued" value={s('licenceIssuedOn') || null} onChange={(x) => set('licenceIssuedOn', x)} />
            <DateField label="Expiry date" value={s('licenceExpiry') || null} onChange={(x) => set('licenceExpiry', x)} />
          </SimpleGrid>,
        ),
        value.licenceCategory
          ? f(
              'licenceCategory',
              <TextInput
                key="licenceCategory"
                label="Category letters"
                description="As printed on the licence, e.g. A, B."
                value={s('licenceCategory')}
                onChange={(e) => set('licenceCategory', e.currentTarget.value.toUpperCase())}
                maxLength={40}
              />,
            )
          : null,
        <Fragment key="licence-scan">{scan('licence', 'licenceNo', 'licenceCategory', 'licenceExpiry')}</Fragment>,
      ],
    ),
    ...group(
      'Passport',
      ['passportNo', 'passportExpiry'],
      [
        f(
          'passportNo',
          <TextInput
            key="passportNo"
            label="Passport number"
            value={s('passportNo')}
            onChange={(e) => set('passportNo', e.currentTarget.value.toUpperCase())}
            {...keep('passportNo')}
            autoComplete="off"
          />,
        ),
        f(
          'passportNo',
          <Select
            key="passportIssueDistrict"
            label="Issuing district"
            searchable
            clearable
            data={districts(value.passportIssueDistrict)}
            value={value.passportIssueDistrict || null}
            onChange={(x) => set('passportIssueDistrict', x)}
          />,
        ),
        f(
          'passportExpiry',
          <SimpleGrid key="passport-dates" cols={{ base: 1, xs: 2 }} spacing="xs">
            <DateField label="Date issued" value={s('passportIssuedOn') || null} onChange={(x) => set('passportIssuedOn', x)} />
            <DateField label="Expiry date" value={s('passportExpiry') || null} onChange={(x) => set('passportExpiry', x)} />
          </SimpleGrid>,
        ),
        <Fragment key="passport-scan">{scan('passport', 'passportNo', 'passportExpiry')}</Fragment>,
      ],
    ),
    ...group(
      'Tax and funds',
      ['pan', 'ssfId', 'citId', 'pfId'],
      [
        f(
          'pan',
          <TextInput
            key="pan"
            label="PAN"
            maxLength={9}
            value={s('pan')}
            onChange={(e) => set('pan', e.currentTarget.value.replace(/\D/g, ''))}
            {...keep('pan')}
            autoComplete="off"
          />,
        ),
        <Row key="funds" cols={3}>
          {[
            f('ssfId', <TextInput key="ssf" label="SSF ID" value={s('ssfId')} onChange={(e) => set('ssfId', e.currentTarget.value)} />),
            f('citId', <TextInput key="cit" label="CIT ID" value={s('citId')} onChange={(e) => set('citId', e.currentTarget.value)} />),
            f('pfId', <TextInput key="pf" label="PF number" value={s('pfId')} onChange={(e) => set('pfId', e.currentTarget.value)} />),
          ]}
        </Row>,
      ],
    ),
  ];
  return <Stack gap="sm">{parts}</Stack>;
}
