import { Avatar, Menu, Text, UnstyledButton, useMantineColorScheme } from '@mantine/core';
import {
  IconCheck,
  IconDeviceDesktop,
  IconFileCertificate,
  IconLogout,
  IconMoon,
  IconShieldLock,
  IconSun,
  IconUserCircle,
} from '@tabler/icons-react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../../auth/AuthProvider';
import { useCompanies } from '../../auth/CompaniesProvider';
import { roleList } from '../../lib/access';
import { useCanOpen } from '../../lib/useAccess';

export function initialsOf(name) {
  return (name ?? '?')
    .split(/\s+/)
    .filter(Boolean)
    .map((p) => p[0])
    .slice(0, 2)
    .join('')
    .toUpperCase();
}

const SCHEMES = [
  { value: 'light', label: 'Light', icon: IconSun },
  { value: 'dark', label: 'Dark', icon: IconMoon },
  { value: 'auto', label: 'Match my device', icon: IconDeviceDesktop },
];

/**
 * The account menu in the header: who is signed in (name, email, roles by their display names, and the company,
 * audit 03 NAV-12), their own pages, the colour scheme, and signing out.
 */
export function AccountMenu() {
  const { user, logout } = useAuth();
  const { active } = useCompanies();
  const { colorScheme, setColorScheme } = useMantineColorScheme();
  const canOpen = useCanOpen();
  const nav = useNavigate();
  const roles = (user?.roles ?? []).filter((r) => r !== 'employee' || (user?.roles ?? []).length === 1);
  const items = [
    { to: '/me/profile', label: 'My profile', icon: IconUserCircle },
    { to: '/me/profile/documents', label: 'My documents', icon: IconFileCertificate },
    { to: '/me/profile/security', label: 'Sign-in security', icon: IconShieldLock },
  ].filter((i) => canOpen(i.to));
  return (
    <Menu position="bottom-end" width={280} offset={8}>
      <Menu.Target>
        <UnstyledButton aria-label={`Account menu for ${user?.name ?? 'you'}`} style={{ borderRadius: 999, display: 'inline-flex' }}>
          <Avatar size={32} radius="xl" color="brand" variant="light">
            {initialsOf(user?.name)}
          </Avatar>
        </UnstyledButton>
      </Menu.Target>
      <Menu.Dropdown>
        <div style={{ padding: '8px 12px 10px' }}>
          <Text size="sm" fw={600} style={{ overflowWrap: 'anywhere' }}>
            {user?.name}
          </Text>
          <Text size="xs" c="dimmed" style={{ overflowWrap: 'anywhere' }}>
            {user?.email}
          </Text>
          {roles.length || active ? (
            <Text size="xs" c="dimmed" mt={4}>
              {[roleList(roles), active?.name].filter(Boolean).join(' · ')}
            </Text>
          ) : null}
        </div>
        <Menu.Divider />
        {items.map((i) => (
          <Menu.Item key={i.to} component={Link} to={i.to} leftSection={<i.icon size={16} stroke={1.6} />}>
            {i.label}
          </Menu.Item>
        ))}
        <Menu.Divider />
        <Menu.Label>Appearance</Menu.Label>
        {SCHEMES.map((s) => (
          <Menu.Item
            key={s.value}
            role="menuitemradio"
            aria-checked={colorScheme === s.value}
            closeMenuOnClick={false}
            leftSection={<s.icon size={16} stroke={1.6} />}
            rightSection={colorScheme === s.value ? <IconCheck size={15} stroke={2} /> : null}
            onClick={() => setColorScheme(s.value)}
          >
            {s.label}
          </Menu.Item>
        ))}
        <Menu.Divider />
        <Menu.Item
          leftSection={<IconLogout size={16} stroke={1.6} />}
          onClick={async () => {
            await logout();
            nav('/login');
          }}
        >
          Sign out
        </Menu.Item>
      </Menu.Dropdown>
    </Menu>
  );
}
