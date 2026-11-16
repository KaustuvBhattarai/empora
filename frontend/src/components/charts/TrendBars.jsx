import { Group, Paper, Text } from '@mantine/core';
import { fmtAd } from '../../lib/format';
import { ColumnChart } from './Charts';

/**
 * A daily rate as columns (the attendance rate of each of the last days), with the average beside the title. A day
 * without a working day has no column. With `hrefFor(point)` each column is a link to that day's records, and
 * `linkHint` says where it goes ("Open the day's attendance").
 */
export function TrendBars({ points, label, max = 100, suffix = '%', height = 190, action, hrefFor, linkHint }) {
  const values = points.map((p) => p.value).filter((v) => v !== null);
  const avg = values.length ? values.reduce((a, b) => a + b, 0) / values.length : null;
  const describe = (i) => {
    const p = points[i];
    if (p.value === null) return `${fmtAd(p.date)}: no working day`;
    const text = `${fmtAd(p.date)}: ${p.value}${suffix}`;
    return hrefFor && linkHint ? `${text}. ${linkHint}` : text;
  };
  return (
    <Paper withBorder p="lg">
      <Group justify="space-between" mb="sm" align="flex-start">
        <div>
          <Text fw={600} size="sm">
            {label}
          </Text>
          <Text size="xs" c="dimmed">
            {points.length ? `${fmtAd(points[0].date)} to ${fmtAd(points[points.length - 1].date)}` : 'No data yet'}
          </Text>
        </div>
        <Group gap="lg">
          {avg !== null ? (
            <div style={{ textAlign: 'right' }}>
              <Text size="xs" c="dimmed">
                Average
              </Text>
              <Text fw={600} className="num">
                {Math.round(avg)}
                {suffix}
              </Text>
            </div>
          ) : null}
          {action}
        </Group>
      </Group>
      {points.length ? (
        <ColumnChart
          labels={points.map((p) => fmtAd(p.date).replace(/ \d{4}$/, ''))}
          series={[{ key: 'value', label, values: points.map((p) => p.value) }]}
          max={max}
          suffix={suffix}
          height={height}
          ariaLabel={label}
          columnLabel={describe}
          hrefFor={hrefFor ? (i) => (points[i].value === null ? null : hrefFor(points[i])) : undefined}
        />
      ) : null}
    </Paper>
  );
}
