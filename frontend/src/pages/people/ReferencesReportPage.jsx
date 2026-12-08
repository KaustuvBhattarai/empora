import { Anchor } from '@mantine/core';
import { RecordReportPage } from './RecordReportPage';

const columns = [
  { key: 'reference', header: 'Reference', render: (r) => r.reference ?? '—' },
  { key: 'organisation', header: 'Organisation', render: (r) => r.organisation ?? '—' },
  { key: 'position', header: 'Position', render: (r) => r.position ?? '—' },
  { key: 'phone', header: 'Phone', render: (r) => r.phone ?? '—' },
  {
    key: 'email',
    header: 'Email',
    render: (r) => (r.email ? <Anchor href={`mailto:${r.email}`} size="sm">{r.email}</Anchor> : '—'),
  },
];

export default function ReferencesReportPage() {
  return (
    <RecordReportPage
      kind="references"
      title="References"
      subtitle="Referees each employee gave, with their organisation, position and contacts."
      noun="reference"
      filename="employee-references"
      columnsId="people-references-report"
      columns={columns}
    />
  );
}
