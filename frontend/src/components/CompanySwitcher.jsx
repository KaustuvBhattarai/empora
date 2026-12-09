import { Badge, Box, Group, Loader, Menu, Text, UnstyledButton } from '@mantine/core';
import { IconCheck, IconSelector } from '@tabler/icons-react';
import { useState } from 'react';
import { useCompanies } from '../auth/CompaniesProvider';
import { roleList } from '../lib/access';
import { toast } from '../lib/toast';

/** Up to two initials of a company's name: the mark of a company without a logo. */
function initials(name) {
  const words = String(name ?? '')
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  return (
    words
      .slice(0, 2)
      .map((w) => Array.from(w)[0])
      .join('')
      .toUpperCase() || '?'
  );
}

/**
 * A company's logo as the circle cropped from it when it was added (Group > Companies, LogoCropper), edge to edge; a
 * company without one shows its initials on a grey circle. Decorative: the company's name is always beside it. The
 * initials are drawn by CSS (data-initials), so they are not text of the button, whose name is the company's.
 */
function CompanyMark({ name, logo, size }) {
  return (
    <span
      className="hj-company-mark"
      data-logo={logo ? true : undefined}
      data-initials={logo ? undefined : initials(name)}
      style={{ '--size': `${size}px` }}
      aria-hidden
    >
      {logo ? <img src={logo} alt="" decoding="async" /> : null}
    </span>
  );
}

/**
 * The company this session works in, and the others the person can switch to. Everyone sees the company they work in;
 * with one company it is a plain pill (no menu), with more it opens the menu. `compact` is the form for the header
 * (name only); without it, the full-width form for the phone drawer (name, code and group). Each company shows its
 * logo (CompanyMark). The menu lists every company with its full name and the person's roles there; a tick marks the
 * current one.
 */
export function CompanySwitcher({ compact }) {
  const { me, active, logos, switchTo } = useCompanies();
  const [busy, setBusy] = useState(null);
  const companies = me?.companies ?? [];
  if (!active) return null;
  const single = companies.length < 2;

  const markSize = compact ? 26 : 34;
  const choose = async (c) => {
    if (c.active || busy) return;
    setBusy(c.id);
    try {
      await switchTo(c.id);
    } catch (e) {
      toast.err(e, 'Could not switch company');
      setBusy(null);
    }
  };

  const face = (
    <Group gap={compact ? 9 : 12} wrap="nowrap">
      {busy ? (
        <span className="hj-company-mark" data-busy style={{ '--size': `${markSize}px` }}>
          <Loader size={16} />
        </span>
      ) : (
        <CompanyMark name={active.name} logo={logos[active.id]} size={markSize} />
      )}
      <div style={{ minWidth: 0, flex: 1 }}>
        {/* The header form is one line (full name on hover and in the menu); the drawer form wraps. */}
        <Text size="sm" fw={500} truncate={compact ? 'end' : undefined} lh={1.25} title={compact ? active.name : undefined}>
          {active.name}
        </Text>
        {compact ? null : (
          <Text size="xs" c="dimmed" lh={1.25}>
            {active.code}
            {me?.groupName ? ` · ${me.groupName}` : ''}
          </Text>
        )}
      </div>
      {single ? null : <IconSelector size={15} color="var(--hj-text-3)" aria-hidden />}
    </Group>
  );

  if (single)
    return (
      <Box
        className={compact ? 'hj-company-switch hj-glass-control' : 'hj-company-switch'}
        data-wide={compact ? undefined : true}
        data-static
        pl={compact ? 10 : 12}
        pr={compact ? 16 : 12}
        py={compact ? 0 : 10}
        h={compact ? 44 : undefined}
        style={{ maxWidth: compact ? 260 : undefined }}
      >
        {face}
      </Box>
    );

  return (
    <Menu position={compact ? 'bottom-end' : 'bottom-start'} width={compact ? 340 : 304} shadow="md" offset={6}>
      <Menu.Target>
        <UnstyledButton
          className={compact ? 'hj-company-switch hj-glass-control' : 'hj-company-switch'}
          data-wide={compact ? undefined : true}
          aria-label={`Working in ${active.name}. Switch company`}
          pl={compact ? 10 : 12}
          pr={compact ? 14 : 12}
          py={compact ? 0 : 10}
          h={compact ? 44 : undefined}
          style={{ maxWidth: compact ? 260 : undefined }}
        >
          {face}
        </UnstyledButton>
      </Menu.Target>
      <Menu.Dropdown>
        <Menu.Label>Switch company</Menu.Label>
        {companies.map((c) => (
          <Menu.Item
            key={c.id}
            onClick={() => void choose(c)}
            disabled={!!busy && busy !== c.id}
            leftSection={<CompanyMark name={c.name} logo={logos[c.id]} size={30} />}
            rightSection={
              c.home || c.active ? (
                <Group gap={8} wrap="nowrap">
                  {c.home ? (
                    <Badge size="xs" variant="light" color="gray">
                      Home
                    </Badge>
                  ) : null}
                  {c.active ? <IconCheck size={15} stroke={2} color="var(--mantine-color-text)" /> : null}
                </Group>
              ) : null
            }
          >
            <Text size="sm" fw={c.active ? 600 : 500} style={{ overflowWrap: 'anywhere' }}>
              {c.name}
            </Text>
            <Text size="xs" c="dimmed">
              {c.code}
              {c.roles.length ? ` · ${roleList(c.roles)}` : ''}
            </Text>
          </Menu.Item>
        ))}
      </Menu.Dropdown>
    </Menu>
  );
}
