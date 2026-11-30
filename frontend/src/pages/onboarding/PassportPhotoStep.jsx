import { Alert, Box, Button, FileButton, Group, List, Slider, Stack, Text } from '@mantine/core';
import { IconArrowLeft, IconArrowRight, IconCamera, IconPhoto } from '@tabler/icons-react';
import { useEffect, useRef, useState } from 'react';
import { uploadFile } from '../../api/files';
import { onboarding as api } from '../../api/people';
import { StatusBadge } from '../../components/StatusBadge';
import { loadError } from '../../lib/errors';
import { ITEM_STATE } from './onboardingSteps';
import { bigEnough, clampOffset, cropRect, outputSize } from './passportCrop';

const FRAME = { width: 238, height: 306 }; // 35 x 45, the size of the crop box on screen
const STEP_PX = 8; // one arrow key press

/** The 35 x 45 crop box: drag (or use the arrow keys) to move the photo, the slider to zoom. */
function CropBox({ img, zoom, offset, onMove }) {
  const drag = useRef(null);
  const s = Math.max(FRAME.width / img.width, FRAME.height / img.height) * zoom;
  const move = (x, y) => onMove(clampOffset(img, FRAME, zoom, x, y));
  return (
    <Box
      role="img"
      aria-label="Photo in the 35 by 45 frame. Use the arrow keys to move it."
      tabIndex={0}
      style={{
        position: 'relative',
        width: FRAME.width,
        height: FRAME.height,
        overflow: 'hidden',
        borderRadius: 8,
        touchAction: 'none',
        cursor: 'grab',
        background: 'var(--hj-sunken)',
        boxShadow: 'inset 0 0 0 1px var(--hj-line-strong)',
        alignSelf: 'center',
      }}
      onPointerDown={(e) => {
        e.currentTarget.setPointerCapture(e.pointerId);
        drag.current = { x: e.clientX - offset.x, y: e.clientY - offset.y };
      }}
      onPointerMove={(e) => drag.current && move(e.clientX - drag.current.x, e.clientY - drag.current.y)}
      onPointerUp={() => {
        drag.current = null;
      }}
      onKeyDown={(e) => {
        const d = { ArrowLeft: [-STEP_PX, 0], ArrowRight: [STEP_PX, 0], ArrowUp: [0, -STEP_PX], ArrowDown: [0, STEP_PX] }[e.key];
        if (!d) return;
        e.preventDefault();
        move(offset.x + d[0], offset.y + d[1]);
      }}
    >
      <img
        src={img.src}
        alt=""
        draggable={false}
        style={{
          position: 'absolute',
          left: '50%',
          top: '50%',
          width: img.width * s,
          height: img.height * s,
          maxWidth: 'none',
          transform: `translate(calc(-50% + ${offset.x}px), calc(-50% + ${offset.y}px))`,
          userSelect: 'none',
          pointerEvents: 'none',
        }}
      />
      {/* Where the face goes: a faint oval, as on a passport photo template. */}
      <Box
        aria-hidden
        style={{
          position: 'absolute',
          left: '22%',
          right: '22%',
          top: '12%',
          height: '58%',
          borderRadius: '50%',
          border: '1.5px dashed rgba(255,255,255,.85)',
          boxShadow: '0 0 0 1px rgba(0,0,0,.15)',
          pointerEvents: 'none',
        }}
      />
    </Box>
  );
}

async function croppedFile(img, zoom, offset) {
  const rect = cropRect(img, FRAME, zoom, offset.x, offset.y);
  const out = outputSize(rect);
  const canvas = document.createElement('canvas');
  canvas.width = out.width;
  canvas.height = out.height;
  canvas.getContext('2d').drawImage(img.el, rect.sx, rect.sy, rect.sw, rect.sh, 0, 0, out.width, out.height);
  const blob = await new Promise((resolve, reject) =>
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('The photo could not be processed.'))), 'image/jpeg', 0.9),
  );
  return new File([blob], 'passport-photo.jpg', { type: 'image/jpeg' });
}

/**
 * The passport-size photo: taken with the front camera or picked, cropped to 35 x 45 here, checked by the server
 * (at least 350 x 450 pixels), kept for HR as a Photograph document and made the profile photo.
 */
export function PassportPhotoStep({ s, onChanged, onBack, onNext }) {
  const item = s.items.find((i) => i.key === 'photo');
  const [img, setImg] = useState(null);
  const [zoom, setZoom] = useState(1);
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => () => img && URL.revokeObjectURL(img.src), [img]);

  const pick = (file) => {
    if (!file) return;
    setError(null);
    const src = URL.createObjectURL(file);
    const el = new Image();
    el.onload = () => {
      setImg({ src, el, width: el.naturalWidth, height: el.naturalHeight });
      setZoom(1);
      setOffset({ x: 0, y: 0 });
    };
    el.onerror = () => setError('That file is not a photo we can read.');
    el.src = src;
  };
  const rect = img ? cropRect(img, FRAME, zoom, offset.x, offset.y) : null;
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const f = await uploadFile(await croppedFile(img, zoom, offset), 'employee_document');
      onChanged(await api.savePhoto(f.id));
      setImg(null);
      onNext();
    } catch (e) {
      setError(loadError(e));
    } finally {
      setBusy(false);
    }
  };
  const m = ITEM_STATE[item?.state] ?? ITEM_STATE.missing;
  const pickers = (
    <Group gap="xs" grow>
      <FileButton accept="image/*" capture="user" onChange={pick}>
        {(props) => (
          <Button {...props} variant="default" leftSection={<IconCamera size={16} stroke={1.6} />}>
            Take a photo
          </Button>
        )}
      </FileButton>
      <FileButton accept="image/jpeg,image/png,image/webp" onChange={pick}>
        {(props) => (
          <Button {...props} variant="default" leftSection={<IconPhoto size={16} stroke={1.6} />}>
            Choose a photo
          </Button>
        )}
      </FileButton>
    </Group>
  );
  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="nowrap">
        <Text fw={500}>Passport-size photo</Text>
        <StatusBadge label={m.label} tone={m.tone} />
      </Group>
      <List size="sm" spacing={4} c="dimmed">
        <List.Item>A plain, light background, such as a white wall.</List.Item>
        <List.Item>Face the camera with your eyes open; no cap or sunglasses.</List.Item>
        <List.Item>Your head and the top of your shoulders inside the frame.</List.Item>
      </List>
      {img ? (
        <Stack gap="sm">
          <CropBox img={img} zoom={zoom} offset={offset} onMove={setOffset} />
          <Text size="xs" c="dimmed" ta="center">
            Drag the photo to place your face in the oval; the slider zooms.
          </Text>
          <Slider
            label={null}
            min={1}
            max={3}
            step={0.01}
            value={zoom}
            onChange={(z) => {
              setZoom(z);
              setOffset((o) => clampOffset(img, FRAME, z, o.x, o.y));
            }}
            aria-label="Zoom"
          />
          {!bigEnough(rect) ? (
            <Alert color="orange" variant="light">
              This photo is too small for a passport photo at this zoom. Zoom out, or take it again closer.
            </Alert>
          ) : null}
          {pickers}
        </Stack>
      ) : (
        pickers
      )}
      {error ? (
        <Alert color="red" variant="light" role="alert">
          {error}
        </Alert>
      ) : null}
      <Group justify="space-between" mt="md">
        <Button variant="subtle" color="gray" leftSection={<IconArrowLeft size={16} stroke={1.6} />} onClick={onBack} disabled={busy}>
          Back
        </Button>
        {img ? (
          <Button
            rightSection={<IconArrowRight size={16} stroke={1.6} />}
            loading={busy}
            disabled={!bigEnough(rect)}
            onClick={() => void save()}
          >
            Use this photo
          </Button>
        ) : (
          <Button
            rightSection={<IconArrowRight size={16} stroke={1.6} />}
            variant={item?.state === 'missing' ? 'default' : 'filled'}
            onClick={onNext}
          >
            {item?.state === 'missing' ? 'Skip for now' : 'Continue'}
          </Button>
        )}
      </Group>
    </Stack>
  );
}
