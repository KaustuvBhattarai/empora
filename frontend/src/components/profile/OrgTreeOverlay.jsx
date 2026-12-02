import { Alert, Anchor, Group, Loader, Modal, Stack, Text, UnstyledButton } from '@mantine/core';
import { IconChevronRight, IconSitemap } from '@tabler/icons-react';
import { Link, useNavigate } from 'react-router-dom';
import { people } from '../../api/people';
import { plural } from '../../lib/format';
import { useQuery } from '../../lib/useQuery';
import { PersonAvatar } from '../people/PersonAvatar';

/** One person in the tree: photo or initials, name, role and how many report to them. A button that opens their record. */
function PersonRow({ node, current, onOpen }) {
  const body = (
    <Group gap="sm" wrap="nowrap" p={8}>
      <PersonAvatar id={node.id} hasAvatar={node.has_avatar} name={node.name_en} size={36} />
      <div style={{ minWidth: 0, flex: 1 }}>
        <Text size="sm" fw={current ? 600 : 500} style={{ overflowWrap: 'anywhere' }}>
          {node.name_en}
        </Text>
        <Text size="xs" c="dimmed" style={{ overflowWrap: 'anywhere' }}>
          {[node.designation, node.unit_name].filter(Boolean).join(' · ') || '—'}
        </Text>
      </div>
      <Text size="xs" c="dimmed" className="num">
        {node.reports ? plural(node.reports, 'direct report', 'direct reports') : 'No direct reports'}
      </Text>
      {current ? null : <IconChevronRight size={16} stroke={1.6} color="var(--hj-muted)" aria-hidden />}
    </Group>
  );
  if (current)
    return (
      <div className="hj-org-current" aria-current="true">
        {body}
      </div>
    );
  return (
    <UnstyledButton className="hj-org-row" onClick={() => onOpen(node.id)} aria-label={`Open ${node.name_en}`}>
      {body}
    </UnstyledButton>
  );
}

/**
 * The org tree around a person (docs/rigo-parity CH-5): their manager above, them, and the people who report to them,
 * each with their own count. Choosing someone opens their record.
 */
export function OrgTreeOverlay({ employeeId, opened, onClose }) {
  const nav = useNavigate();
  const q = useQuery(() => people.orgChartAround(employeeId), [employeeId, opened], { enabled: opened });
  const open = (id) => {
    onClose();
    nav(`/employees/${id}`);
  };
  const d = q.data;
  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title="Reporting line"
      centered
      size="min(560px, 94vw)"
      classNames={{ content: 'hj-glass' }}
      overlayProps={{ backgroundOpacity: 0.25, blur: 6 }}
    >
      {q.error ? <Alert color="red">{String(q.error)}</Alert> : null}
      {!d && !q.error ? (
        <Group justify="center" p="lg">
          <Loader size="sm" />
        </Group>
      ) : null}
      {d ? (
        <Stack gap="md">
          <div>
            <Text size="xs" c="dimmed" fw={600} mb={4}>
              Reports to
            </Text>
            {d.manager ? <PersonRow node={d.manager} onOpen={open} /> : <Text size="sm">Nobody: top of the reporting line</Text>}
          </div>
          <PersonRow node={d.person} current onOpen={open} />
          <div>
            <Text size="xs" c="dimmed" fw={600} mb={4}>
              {d.reports.length ? `Direct reports (${d.reports.length})` : 'Direct reports'}
            </Text>
            {d.reports.length ? (
              <Stack gap={2}>
                {d.reports.map((r) => (
                  <PersonRow key={r.id} node={r} onOpen={open} />
                ))}
              </Stack>
            ) : (
              <Text size="sm">Nobody reports to them.</Text>
            )}
          </div>
          <Group justify="flex-end">
            <Anchor component={Link} to={`/people/org-chart?focus=${encodeURIComponent(employeeId)}`} size="sm" onClick={onClose}>
              <IconSitemap size={14} stroke={1.7} style={{ verticalAlign: -2, marginRight: 6 }} aria-hidden />
              Open in org chart
            </Anchor>
          </Group>
        </Stack>
      ) : null}
    </Modal>
  );
}
