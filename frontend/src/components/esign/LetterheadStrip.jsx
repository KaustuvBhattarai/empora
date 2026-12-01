import { Anchor, Button, FileButton, Popover, Stack, Text, TextInput, UnstyledButton } from '@mantine/core';
import { IconPhotoPlus, IconTrash, IconUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { toast } from '../../lib/toast';
import { pngDataUrl, readDataUrl } from './images';

/** A logo file as a PNG data URL (an SVG or WebP logo cannot go into the PDF as it is); null when it cannot be read. */
export async function logoFromFile(file) {
  if (!file) return null;
  return pngDataUrl(await readDataUrl(file).catch(() => null), 600);
}

/**
 * The letterhead at the top of the page, as the PDF draws it on page 1 (not part of the text): the logo (or an
 * "Add logo" slot), the company's name and up to four lines, and the accent rule. Click the logo to upload, replace or
 * remove it; click the name and lines to change them. `onChange(patch)` changes the letterhead; `onSettings` opens
 * the Letterhead tab.
 */
export function LetterheadStrip({ letterhead, onChange, onSettings }) {
  const [logoOpen, setLogoOpen] = useState(false);
  const [textOpen, setTextOpen] = useState(false);
  const lh = letterhead ?? {};
  const lines = [0, 1, 2, 3].map((i) => lh.lines?.[i] ?? '');
  const shown = lines.filter((l) => l.trim());

  const upload = async (file) => {
    const png = await logoFromFile(file);
    if (png) {
      onChange?.({ logo: png });
      setLogoOpen(false);
    } else if (file) toast.err(new Error('That picture could not be used as a logo. Try a PNG or JPEG.'), 'Logo not changed');
  };

  return (
    <div className="hj-lh" contentEditable={false} style={{ '--lh-accent': /^#[0-9a-fA-F]{6}$/.test(lh.accent ?? '') ? lh.accent : '#9aa2ad' }}>
      <div className="hj-lh-row">
        <Popover opened={logoOpen} onChange={setLogoOpen} position="bottom-start" shadow="md" width={220} withinPortal trapFocus>
          <Popover.Target>
            <UnstyledButton
              className="hj-lh-logo"
              data-empty={lh.logo ? undefined : true}
              onClick={() => setLogoOpen((o) => !o)}
              aria-label={lh.logo ? 'Change the logo' : 'Add a logo'}
              title={lh.logo ? 'Change the logo' : 'Add a logo'}
            >
              {lh.logo ? (
                <img src={lh.logo} alt="Company logo" />
              ) : (
                <>
                  <IconPhotoPlus size={16} stroke={1.6} /> <span>Add logo</span>
                </>
              )}
            </UnstyledButton>
          </Popover.Target>
          <Popover.Dropdown p="xs">
            <Stack gap={6}>
              <FileButton onChange={upload} accept="image/png,image/jpeg,image/svg+xml,image/webp,image/gif">
                {(props) => (
                  <Button {...props} size="compact-sm" variant="light" leftSection={<IconUpload size={14} />} data-autofocus>
                    {lh.logo ? 'Upload another logo' : 'Upload logo'}
                  </Button>
                )}
              </FileButton>
              {lh.logo ? (
                <Button
                  size="compact-sm"
                  variant="subtle"
                  color="red"
                  leftSection={<IconTrash size={14} />}
                  onClick={() => {
                    onChange?.({ logo: '' });
                    setLogoOpen(false);
                  }}
                >
                  Remove logo
                </Button>
              ) : null}
              {onSettings ? (
                <Anchor
                  component="button"
                  type="button"
                  size="xs"
                  onClick={() => {
                    setLogoOpen(false);
                    onSettings();
                  }}
                >
                  Letterhead settings
                </Anchor>
              ) : null}
            </Stack>
          </Popover.Dropdown>
        </Popover>

        <Popover opened={textOpen} onChange={setTextOpen} position="bottom-start" shadow="md" width={300} withinPortal trapFocus>
          <Popover.Target>
            <UnstyledButton className="hj-lh-text" onClick={() => setTextOpen((o) => !o)} aria-label="Change the company's name and lines" title="Change the name and lines">
              <span className="hj-lh-name">{lh.name?.trim() || 'Company name'}</span>
              {shown.map((l, i) => (
                <span key={i} className="hj-lh-line">
                  {l}
                </span>
              ))}
            </UnstyledButton>
          </Popover.Target>
          <Popover.Dropdown p="xs" onKeyDown={(e) => e.key === 'Enter' && setTextOpen(false)}>
            <Stack gap={6}>
              <TextInput
                size="xs"
                label="Company name"
                maxLength={160}
                value={lh.name ?? ''}
                onChange={(e) => onChange?.({ name: e.currentTarget.value })}
                data-autofocus
              />
              {lines.map((l, i) => (
                <TextInput
                  key={i}
                  size="xs"
                  aria-label={`Letterhead line ${i + 1}`}
                  placeholder={i === 0 ? 'Address' : i === 1 ? 'Phone, email' : 'Another line'}
                  maxLength={160}
                  value={l}
                  onChange={(e) => {
                    const next = [...lines];
                    next[i] = e.currentTarget.value;
                    onChange?.({ lines: next });
                  }}
                />
              ))}
              <Text size="xs" c="dimmed">
                Printed at the top of page 1.
              </Text>
            </Stack>
          </Popover.Dropdown>
        </Popover>
      </div>
      <div className="hj-lh-rule" />
    </div>
  );
}
