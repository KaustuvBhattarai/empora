import { Avatar } from '@mantine/core';
import { avatarUrl } from '../../api/people';

/** The hues initials are drawn in. A name always gets the same one, so a person is recognisable in a list. */
export const AVATAR_COLORS = ['blue', 'indigo', 'grape', 'pink', 'orange', 'teal', 'cyan', 'red'];

/**
 * A person's photo when they have one, otherwise their initials on a soft tint chosen from their name. `id` and
 * `hasAvatar` are only needed where a photo may exist.
 */
export function PersonAvatar({ id, name, hasAvatar, size = 40, version, ...rest }) {
  const src = hasAvatar && id ? `${avatarUrl(id)}${version ? `?v=${version}` : ''}` : null;
  const known = typeof name === 'string' && name.trim().length > 0;
  return (
    <Avatar
      src={src}
      name={known ? name : undefined}
      alt={known ? name : ''}
      size={size}
      radius="xl"
      color={known ? 'initials' : 'gray'}
      allowedInitialsColors={AVATAR_COLORS}
      variant="light"
      {...rest}
    />
  );
}
