import { Button, FileButton, Group } from '@mantine/core';
import { IconCamera, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';
import { uploadFile } from '../../api/files';
import { people } from '../../api/people';
import { squareJpeg } from '../../lib/photo';
import { toast } from '../../lib/toast';
import { PersonAvatar } from './PersonAvatar';

/** Profile photo with change and remove; `employeeId` set means HR is editing someone else's photo. */
export function AvatarEditor({ id, name, hasAvatar, self, onChanged }) {
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);
  const change = async (f) => {
    if (!f) return;
    setBusy(true);
    try {
      const up = await uploadFile(await squareJpeg(f), 'avatar');
      if (self) await people.setMyAvatar(up.id);
      else await people.setAvatar(id, up.id);
      setVersion(Date.now());
      toast.ok('Photo updated.');
      onChanged();
    } catch (e) {
      toast.err(e, 'Photo not saved');
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    setBusy(true);
    try {
      if (self) await people.removeMyAvatar();
      else await people.removeAvatar(id);
      toast.ok('Photo removed.');
      onChanged();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Group gap="md" wrap="nowrap">
      <PersonAvatar id={id} name={name} hasAvatar={hasAvatar} size={64} version={version} />
      <Group gap="xs">
        <FileButton accept="image/jpeg,image/png,image/webp" onChange={change}>
          {(props) => (
            <Button {...props} size="xs" variant="default" loading={busy} leftSection={<IconCamera size={14} stroke={1.6} />}>
              {hasAvatar ? 'Change photo' : 'Add a photo'}
            </Button>
          )}
        </FileButton>
        {hasAvatar ? (
          <Button
            size="xs"
            variant="subtle"
            color="red"
            disabled={busy}
            onClick={remove}
            leftSection={<IconTrash size={14} stroke={1.6} />}
          >
            Remove
          </Button>
        ) : null}
      </Group>
    </Group>
  );
}
