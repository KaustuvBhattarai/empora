import { Text } from '@mantine/core';
import { dualDate } from '../../lib/format';
import { RecordReportPage } from './RecordReportPage';

/** A date as Bikram Sambat over the AD date, as the other People reports show dates. */
function DualDate({ value }) {
  if (!value) return '—';
  const d = dualDate(value);
  return (
    <div style={{ whiteSpace: 'nowrap' }}>
      <Text size="sm" className="num">
        {d.bs}
      </Text>
      <Text size="xs" c="dimmed" className="num">
        {d.ad}
      </Text>
    </div>
  );
}

const columns = [
  { key: 'organisation', header: 'Organisation', render: (r) => r.organisation ?? '—' },
  { key: 'designation', header: 'Designation', render: (r) => r.designation ?? '—' },
  { key: 'city', header: 'City', render: (r) => r.city ?? '—' },
  { key: 'country', header: 'Country', render: (r) => r.country ?? '—', hideOnMobile: true },
  { key: 'from_date', header: 'From', render: (r) => <DualDate value={r.from_date} /> },
  { key: 'to_date', header: 'To', render: (r) => <DualDate value={r.to_date} /> },
  {
    key: 'responsibilities',
    header: 'Responsibilities',
    hideOnMobile: true,
    render: (r) => (r.responsibilities ? <Text size="sm">{r.responsibilities}</Text> : '—'),
  },
  { key: 'reason_for_leaving', header: 'Reason for leaving', hideOnMobile: true, render: (r) => r.reason_for_leaving ?? '—' },
];

export default function ExperienceReportPage() {
  return (
    <RecordReportPage
      kind="experience"
      title="Experience"
      subtitle="Previous employment of each employee: organisation, designation, city, dates and responsibilities."
      noun="record"
      filename="employee-experience"
      columnsId="people-experience-report"
      columns={columns}
    />
  );
}
