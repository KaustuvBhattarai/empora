import { Menu, Text, UnstyledButton } from '@mantine/core';
import {
  IconCheck,
  IconCompass,
  IconFileCertificate,
  IconLogout,
  IconPalette,
  IconSelector,
  IconShieldLock,
  IconUserCircle,
} from '@tabler/icons-react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../../auth/AuthProvider';
import { useCompanies } from '../../auth/CompaniesProvider';
import { roleList } from '../../lib/access';
import { useCanOpen } from '../../lib/useAccess';
import { useLook } from '../AppearanceProvider';
import { LOOKS } from '../looks';
import { PersonAvatar } from '../people/PersonAvatar';
import { startTour } from '../tour/tour';

/** The initials the avatar shows, as Mantine draws them: "Sita Ram Sharma" -> "SR", "Sita" -> "SI". */
function avatarInitials(name) {
  const words = String(name).trim().split(' ').filter(Boolean);
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return words
    .map((w) => w[0])
    .slice(0, 2)
    .join('')
    .toUpperCase();
}

/**
 * The account menu: who is signed in (name, email, roles by their display names, and the company), their own pages,
 * the look of the app, and signing out. `row` is the form at the foot of the sidebar (avatar, name and role); without
 * it, the avatar alone for the phone toolbar.
 */
export function AccountMenu({ row = false }) {
  const { user, logout } = useAuth();
  const { active } = useCompanies();
  const [look, setLook] = useLook();
  const canOpen = useCanOpen();
  const nav = useNavigate();
  const roles = (user?.roles ?? []).filter((r) => r !== 'employee' || (user?.roles ?? []).length === 1);
  const roleLine = [roleList(roles), active?.name].filter(Boolean).join(', ');
  const items = [
    { to: '/me/profile', label: 'My profile', icon: IconUserCircle },
    { to: '/me/profile/documents', label: 'My documents', icon: IconFileCertificate },
    { to: '/me/profile/security', label: 'Sign-in security', icon: IconShieldLock },
    { to: '/me/profile/appearance', label: 'Appearance', icon: IconPalette },
  ].filter((i) => canOpen(i.to));
  // Names begin with what the button shows (WCAG 2.5.3, UX-013), so "click Sita Sharma" or "click SS" works by voice.
  const avatarLabel = user?.name ? `${avatarInitials(user.name)}, account menu for ${user.name}` : 'Account menu';
  return (
    <Menu position={row ? 'top-start' : 'bottom-end'} width={288} offset={8}>
      <Menu.Target>
        {row ? (
          // Named by what it shows (WCAG 2.5.3): the name and role line, then "account menu" for screen readers.
          <button type="button" className="hj-account" data-tour="account">
            <span aria-hidden style={{ display: 'inline-flex' }}>
              <PersonAvatar name={user?.name} size={34} />
            </span>
            <span style={{ minWidth: 0, flex: 1 }}>
              <span className="hj-account-name">{user?.name ?? 'Account'}</span>
              {roleLine ? <span className="hj-account-role">{roleLine}</span> : null}
              <span className="hj-visually-hidden">, account menu</span>
            </span>
            <IconSelector size={15} stroke={1.8} color="var(--hj-text-3)" aria-hidden />
          </button>
        ) : (
          <UnstyledButton
            aria-label={avatarLabel}
            data-tour="account"
            style={{ borderRadius: 999, display: 'inline-flex', margin: '0 2px' }}
          >
            <PersonAvatar name={user?.name} size={32} />
          </UnstyledButton>
        )}
      </Menu.Target>
      <Menu.Dropdown>
        <div style={{ padding: '8px 10px 10px' }}>
          <Text size="sm" fw={600} style={{ overflowWrap: 'anywhere' }}>
            {user?.name}
          </Text>
          <Text size="xs" c="dimmed" style={{ overflowWrap: 'anywhere' }}>
            {user?.email}
          </Text>
          {roleLine ? (
            <Text size="xs" c="dimmed" mt={4}>
              {roleLine}
            </Text>
          ) : null}
        </div>
        <Menu.Divider />
        {items.map((i) => (
          <Menu.Item key={i.to} component={Link} to={i.to} leftSection={<i.icon size={17} stroke={1.6} />}>
            {i.label}
          </Menu.Item>
        ))}
        {/* The tour points at Home's clock button and the person's own pages, so it is for people with an employee record. */}
        {user?.employeeId ? (
          <Menu.Item leftSection={<IconCompass size={17} stroke={1.6} />} onClick={startTour}>
            Take the tour again
          </Menu.Item>
        ) : null}
        <Menu.Divider />
        <Menu.Label>Look</Menu.Label>
        {LOOKS.map((s) => (
          <Menu.Item
            key={s.value}
            role="menuitemradio"
            aria-checked={look === s.value}
            closeMenuOnClick={false}
            leftSection={<s.icon size={17} stroke={1.6} />}
            rightSection={look === s.value ? <IconCheck size={15} stroke={2.2} color="var(--hj-accent-text)" /> : null}
            onClick={() => setLook(s.value)}
          >
            {s.label}
          </Menu.Item>
        ))}
        <Menu.Divider />
        <Menu.Item
          leftSection={<IconLogout size={17} stroke={1.6} />}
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
