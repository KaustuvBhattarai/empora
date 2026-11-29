import { ActionIcon, Loader, Menu, Tooltip } from '@mantine/core';
import { IconCamera, IconPhotoEdit, IconTrash } from '@tabler/icons-react';
import { useRef, useState } from 'react';
import { uploadFile } from '../../api/files';
import { people } from '../../api/people';
import { squareJpeg } from '../../lib/photo';
import { toast } from '../../lib/toast';
import { PersonAvatar } from '../people/PersonAvatar';
import './profile.css';

const ACCEPT = 'image/jpeg,image/png,image/webp';

/**
 * The hero's photo: the person's photo or initials, large. With `editable`, a camera button on its edge adds a photo,
 * or offers to change or remove the one there is (`self`: the signed-in person's own photo; otherwise HR's change to
 * someone else's).
 */
export function ProfilePhoto({ id, name, hasAvatar, size = 104, editable = false, self = false, onChanged }) {
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);
  // One file field outside the menu: a field inside the menu would be gone by the time the person picks a file.
  const picker = useRef(null);
  const pick = () => picker.current?.click();
  const change = async (f) => {
    if (!f) return;
    setBusy(true);
    try {
      const up = await uploadFile(await squareJpeg(f), 'avatar');
      if (self) await people.setMyAvatar(up.id);
      else await people.setAvatar(id, up.id);
      setVersion(Date.now());
      toast.ok('Photo updated.');
      onChanged?.();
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
      onChanged?.();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const icon = busy ? <Loader size={14} /> : <IconCamera size={17} stroke={1.7} />;
  return (
    <div className="hj-pf-photo">
      <PersonAvatar id={id} name={name} hasAvatar={hasAvatar} size={size} version={version} radius={size} />
      {editable ? (
        <div className="hj-pf-photo-edit">
          <input
            ref={picker}
            type="file"
            accept={ACCEPT}
            hidden
            tabIndex={-1}
            aria-hidden="true"
            onChange={(ev) => {
              const f = ev.currentTarget.files?.[0];
              // Cleared at once, so picking the same file again still counts as a change.
              ev.currentTarget.value = '';
              void change(f);
            }}
          />
          {hasAvatar ? (
            <Menu position="bottom-start" width={200}>
              <Menu.Target>
                <Tooltip label="Change or remove photo">
                  <ActionIcon size={36} aria-label="Change or remove photo" disabled={busy}>
                    {icon}
                  </ActionIcon>
                </Tooltip>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Item leftSection={<IconPhotoEdit size={16} stroke={1.6} />} onClick={pick}>
                  Change photo
                </Menu.Item>
                <Menu.Item color="red" leftSection={<IconTrash size={16} stroke={1.6} />} onClick={remove}>
                  Remove photo
                </Menu.Item>
              </Menu.Dropdown>
            </Menu>
          ) : (
            <Tooltip label="Add a photo">
              <ActionIcon size={36} aria-label="Add a photo" disabled={busy} onClick={pick}>
                {icon}
              </ActionIcon>
            </Tooltip>
          )}
        </div>
      ) : null}
    </div>
  );
}
