import { Text } from '@mantine/core';
import { RecordReportPage } from './RecordReportPage';

const columns = [
  { key: 'level', header: 'Level', render: (r) => r.level ?? '—' },
  { key: 'degree', header: 'Degree', render: (r) => r.degree ?? '—' },
  { key: 'field', header: 'Field', render: (r) => r.field ?? '—', hideOnMobile: true },
  { key: 'institution', header: 'Institution', render: (r) => r.institution ?? '—' },
  { key: 'board', header: 'Board or university', render: (r) => r.board ?? '—', hideOnMobile: true },
  { key: 'country', header: 'Country', render: (r) => r.country ?? '—', hideOnMobile: true },
  { key: 'passed_month', header: 'Passed month', align: 'right', render: (r) => (r.passed_month == null ? '—' : r.passed_month) },
  { key: 'passed_year', header: 'Passed year', align: 'right', render: (r) => (r.passed_year == null ? '—' : r.passed_year) },
  {
    key: 'major_subjects',
    header: 'Major subjects',
    hideOnMobile: true,
    render: (r) => (r.major_subjects ? <Text size="sm">{r.major_subjects}</Text> : '—'),
  },
  { key: 'result', header: 'Result', align: 'right', render: (r) => r.result ?? '—' },
];

export default function EducationReportPage() {
  return (
    <RecordReportPage
      kind="education"
      title="Education"
      subtitle="Every qualification on file: level, degree, institution, country, major subjects and the year passed."
      noun="qualification"
      filename="employee-education"
      columnsId="people-education-report"
      columns={columns}
    />
  );
}
