import { Button, FileButton, Group, Stack, Text } from '@mantine/core';
import { IconCrop, IconPhoto } from '@tabler/icons-react';
import { useRef, useState } from 'react';
import { toast } from '../lib/toast';
import { LogoCropper } from './LogoCropper';

const MAX_LOGO_BYTES = 140_000; // the stored data URL is at most 200,000 characters

function readLogo(file) {
  return new Promise((resolve, reject) => {
    if (!file) return resolve(null);
    if (!/^image\/(png|jpeg|svg\+xml)$/.test(file.type)) return reject(new Error('Use a PNG, JPEG or SVG image.'));
    if (file.size > MAX_LOGO_BYTES) return reject(new Error('The logo is too large; use an image under 140 KB.'));
    const r = new FileReader();
    r.onload = () => resolve(String(r.result));
    r.onerror = () => reject(new Error('Could not read that file.'));
    r.readAsDataURL(file);
  });
}

/**
 * A company's logo: choose an image, crop the circle the company switcher shows, or remove it. Used on Group >
 * Companies and on the company's own Company tab in Settings. Controlled: `value` is {logoDataUrl, logoCircleDataUrl}
 * and `onChange` gets the new pair. While cropping, the cropper replaces the field; `onCropping(true|false)` lets a
 * dialog hide the rest of its form.
 */
export function CompanyLogoField({ value, onChange, onCropping, disabled }) {
  const [crop, setCrop] = useState(null); // {src}: the logo being cropped
  const resetFile = useRef(null);
  const startCrop = (c) => {
    setCrop(c);
    onCropping?.(!!c);
  };
  const chooseLogo = async (file) => {
    resetFile.current?.();
    try {
      const url = await readLogo(file);
      if (url) startCrop({ src: url });
    } catch (ex) {
      toast.err(ex, 'Logo not used');
    }
  };
  if (crop)
    return (
      <LogoCropper
        src={crop.src}
        onCancel={() => startCrop(null)}
        onDone={(circle) => {
          onChange({ logoDataUrl: crop.src, logoCircleDataUrl: circle });
          startCrop(null);
        }}
      />
    );
  const { logoDataUrl, logoCircleDataUrl } = value ?? {};
  return (
    <div>
      <Text size="sm" fw={500}>
        Logo
      </Text>
      <Text size="xs" c="dimmed">
        PNG, JPEG or SVG under 140 KB. You crop a circle of it for the company switcher; payslips and letters use the whole logo.
      </Text>
      <Group gap="lg" mt="xs" align="center">
        {logoDataUrl ? (
          <Group gap="md" wrap="nowrap" align="flex-start">
            <Stack gap={4} align="center">
              <img className="hj-logo-shot" src={logoDataUrl} alt="" />
              <Text size="xs" c="dimmed">
                Logo
              </Text>
            </Stack>
            <Stack gap={4} align="center">
              {logoCircleDataUrl ? (
                <img className="hj-logo-shot" data-circle src={logoCircleDataUrl} alt="" />
              ) : (
                <span className="hj-logo-shot" data-circle data-empty />
              )}
              <Text size="xs" c="dimmed">
                In the switcher
              </Text>
            </Stack>
          </Group>
        ) : null}
        <Group gap="xs">
          <FileButton resetRef={resetFile} accept="image/png,image/jpeg,image/svg+xml" onChange={chooseLogo} disabled={disabled}>
            {(props) => (
              <Button {...props} variant="default" size="xs" leftSection={<IconPhoto size={15} stroke={1.6} />}>
                {logoDataUrl ? 'Replace logo' : 'Choose an image'}
              </Button>
            )}
          </FileButton>
          {logoDataUrl ? (
            <Button
              variant="default"
              size="xs"
              leftSection={<IconCrop size={15} stroke={1.6} />}
              disabled={disabled}
              onClick={() => startCrop({ src: logoDataUrl })}
            >
              {logoCircleDataUrl ? 'Change crop' : 'Crop for the switcher'}
            </Button>
          ) : null}
          {logoDataUrl ? (
            <Button
              variant="subtle"
              color="red"
              size="xs"
              disabled={disabled}
              onClick={() => onChange({ logoDataUrl: null, logoCircleDataUrl: null })}
            >
              Remove logo
            </Button>
          ) : null}
        </Group>
      </Group>
    </div>
  );
}
