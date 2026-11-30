import { Button, Group, Paper, Select, SimpleGrid, Stack, Table, Text } from '@mantine/core';
import { Link } from 'react-router-dom';
import { engage } from '../../api/engage';
import { insights } from '../../api/insights';
import { DateField } from '../../components/BsDatePicker';
import { ChartCard } from '../../components/charts/ChartCard';
import { LineChart } from '../../components/charts/Charts';
import { WEEKDAYS } from '../../components/engage/SurveyForms';
import { ErrorState } from '../../components/feedback';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const BAND = { low: 'Low', medium: 'Moderate', high: 'High' };
const fmt = (v) => (v === null || v === undefined ? '—' : Number(v).toLocaleString('en-US', { maximumFractionDigits: 1 }));

function Figure({ label, value, band, note, suffix = '' }) {
  return (
    <Paper withBorder p="md" radius="lg">
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text fz={28} fw={600} lh={1.2}>
        {value === null || value === undefined ? '—' : `${fmt(value)}${suffix}`}
      </Text>
      <Text size="xs" c="dimmed">
        {[band ? BAND[band] : null, note].filter(Boolean).join(' · ') || ' '}
      </Text>
    </Paper>
  );
}

function SimpleTable({ columns, rows, empty }) {
  if (!rows.length) {
    return (
      <Text size="sm" c="dimmed">
        {empty}
      </Text>
    );
  }
  return (
    <Table.ScrollContainer minWidth={520}>
      <Table>
        <Table.Thead>
          <Table.Tr>
            {columns.map((c, i) => (
              <Table.Th key={c} ta={i ? 'right' : undefined}>
                {c}
              </Table.Th>
            ))}
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {rows.map((r) => (
            <Table.Tr key={r.key}>
              {r.cells.map((c, i) => (
                <Table.Td key={i} ta={i ? 'right' : undefined}>
                  {c}
                </Table.Td>
              ))}
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}

/**
 * Rigo's Pulse Survey screens (EV-21): Employee Engagement Summary (the three figures in Rigo's bands, the risk counts
 * and twelve months of the engagement index), Survey Response by area, the Employee Engagement Index and Red Flags.
 * The per-person views need a named pulse; an anonymous one shows nothing below its minimum group.
 */
export default function PulsePage() {
  const [f, setFilters] = useUrlFilters({ from: '', to: '', branch: '', unit: '' });
  const q = {
    ...(f.from ? { from: f.from } : {}),
    ...(f.to ? { to: f.to } : {}),
    ...(f.branch ? { branchId: f.branch } : {}),
    ...(f.unit ? { orgUnitId: f.unit } : {}),
  };
  const key = JSON.stringify(q);
  const summary = useQuery(() => engage.pulseSummary(q), [key]);
  const areas = useQuery(() => engage.pulseAreas(q), [key]);
  const index = useQuery(() => engage.pulseIndex(q), [key]);
  const flags = useQuery(() => engage.pulseRedFlags(q), [key]);
  const opts = useQuery(() => insights.filters(), []);
  const settings = useQuery(() => engage.values(), []);
  const s = summary.data;
  const setDay = async (v) => {
    try {
      await engage.saveSettings({ pulseWeekday: Number(v) });
      toast.ok(`Pulse rounds now open on ${WEEKDAYS[Number(v) - 1]}, from the next round.`);
      await settings.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const trend = s?.trend ?? [];
  return (
    <>
      <PageHeader
        title="Pulse"
        subtitle="Engagement from the weekly pulse survey. Anonymous rounds count once they close, and only from enough answers."
        actions={
          <Group gap="xs" align="flex-end">
            <Select
              size="xs"
              w={150}
              label="Pulse day"
              allowDeselect={false}
              disabled={!settings.data}
              value={String(settings.data?.pulseWeekday ?? 1)}
              onChange={(v) => v && void setDay(v)}
              data={WEEKDAYS.map((d, i) => ({ value: String(i + 1), label: d }))}
            />
            <Button size="xs" variant="default" component={Link} to="/engage/surveys">
              Pulse surveys
            </Button>
          </Group>
        }
      />
      <Group gap="sm" align="flex-end" wrap="wrap" mb="md">
        <DateField label="From" w={170} value={f.from || null} onChange={(v) => setFilters({ from: v ?? '' })} />
        <DateField label="To" w={170} value={f.to || null} minDate={f.from || undefined} onChange={(v) => setFilters({ to: v ?? '' })} />
        <Select
          label="Branch"
          placeholder="All"
          clearable
          w={180}
          value={f.branch || null}
          onChange={(v) => setFilters({ branch: v ?? '' })}
          data={(opts.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name }))}
        />
        <Select
          label="Department"
          placeholder="All"
          clearable
          searchable
          w={200}
          value={f.unit || null}
          onChange={(v) => setFilters({ unit: v ?? '' })}
          data={(opts.data?.orgUnits ?? []).map((u) => ({ value: u.id, label: u.name }))}
        />
        {f.from || f.to || f.branch || f.unit ? (
          <Button variant="subtle" size="sm" onClick={() => setFilters({ from: '', to: '', branch: '', unit: '' })}>
            Clear
          </Button>
        ) : null}
      </Group>
      {summary.error ? (
        <ErrorState title="Could not load the pulse" error={summary.error} onRetry={() => void summary.reload()} />
      ) : (
        <Stack gap="xl">
          {s?.hidden ? (
            <Text size="sm" c="dimmed">
              Fewer answers than the pulse&apos;s minimum group in this selection, so no figures are shown.
            </Text>
          ) : null}
          <SimpleGrid cols={{ base: 1, sm: 3 }}>
            <Figure
              label="Engagement index"
              value={s?.engagement.value}
              band={s?.engagement.band}
              note={
                s?.engagement.change !== null && s?.engagement.change !== undefined
                  ? `${s.engagement.change > 0 ? '+' : ''}${fmt(s.engagement.change)} on the period before`
                  : null
              }
            />
            <Figure label="Favourable score" value={s?.favourable.value} band={s?.favourable.band} suffix="%" />
            <Figure label="Satisfaction index" value={s?.satisfaction.value} band={s?.satisfaction.band} />
          </SimpleGrid>
          {s?.risks ? (
            <SimpleGrid cols={{ base: 1, sm: 3 }}>
              <Figure label="Turnover risk" value={s.risks.turnover} note="people flagged" />
              <Figure label="Burnout risk" value={s.risks.burnout} note="people flagged" />
              <Figure label="Isolation risk" value={s.risks.isolation} note="people flagged" />
            </SimpleGrid>
          ) : s ? (
            <Text size="sm" c="dimmed">
              Risks and the index by person need a named pulse. Every pulse so far is anonymous.
            </Text>
          ) : null}
          <ChartCard
            title="Engagement index, month by month"
            subtitle={`${s?.responses ?? 0} responses in the period · a month with too few answers is left blank`}
            table={{
              columns: ['Month', 'Engagement index', 'Responses'],
              rows: trend.map((t) => [t.label, t.engagement ?? '', t.responses]),
            }}
          >
            <LineChart
              ariaLabel="Engagement index by month"
              labels={trend.map((t) => t.label)}
              series={[{ key: 'e', label: 'Engagement index', values: trend.map((t) => t.engagement) }]}
            />
          </ChartCard>
          <Paper withBorder p="lg">
            <SectionTitle hint="Responses, the average rating out of 5 and the index of each area.">Survey response by area</SectionTitle>
            <SimpleTable
              columns={['Area', 'Responses', 'Average', 'Index']}
              empty="No pulse answers in this selection."
              rows={(areas.data?.areas ?? []).map((a) => ({
                key: a.area,
                cells: [a.label, a.responses, a.hidden ? 'Too few' : fmt(a.average), a.hidden ? '—' : fmt(a.index)],
              }))}
            />
          </Paper>
          {index.data?.named ? (
            <Paper withBorder p="lg">
              <SectionTitle hint="Named pulse rounds put to each person in the period, answered and skipped.">
                Engagement index by person
              </SectionTitle>
              <SimpleTable
                columns={['Employee', 'Prompts', 'Responses', 'Skips', 'Response rate', 'Index']}
                empty="No one was asked in this period."
                rows={index.data.people.map((p) => ({
                  key: p.employee.id,
                  cells: [
                    `${p.employee.name} (${p.employee.empCode})`,
                    p.prompts,
                    p.responses,
                    p.skips,
                    p.responseRate === null ? '—' : `${fmt(p.responseRate)}%`,
                    p.index === null ? '—' : `${fmt(p.index)}${p.band ? ` · ${BAND[p.band]}` : ''}`,
                  ],
                }))}
              />
            </Paper>
          ) : null}
          {flags.data?.named ? (
            <Paper withBorder p="lg">
              <SectionTitle hint={`People whose index in a risk's areas is below ${flags.data.threshold}, over at least two answers.`}>
                Red flags
              </SectionTitle>
              <SimpleTable
                columns={['Employee', 'Risks']}
                empty="No one is flagged in this period."
                rows={flags.data.flags.map((x) => ({
                  key: x.employee.id,
                  cells: [`${x.employee.name} (${x.employee.empCode})`, x.risks.map((r) => `${r.label} ${fmt(r.index)}`).join(' · ')],
                }))}
              />
            </Paper>
          ) : null}
        </Stack>
      )}
    </>
  );
}
