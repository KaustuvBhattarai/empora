import { Alert, Button, FileButton, Group, Paper, SegmentedControl, Slider, Stack, Switch, Text } from '@mantine/core';
import { IconAlertCircle, IconCheck, IconPhoto, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';
import { useAppearance, useLook } from '../../components/AppearanceProvider';
import { LOOKS } from '../../components/looks';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { PICTURE_TYPES, WALLPAPERS } from '../../lib/appearance';
import { ACCENTS, accentSwatch } from '../../theme';

/** What each look is, in a line under its name. */
const LOOK_HINT = {
  light: 'Bright, for daytime.',
  dark: 'Soft dark gray.',
  black: 'True black. Easy on the eyes at night, and on battery on OLED screens.',
  auto: 'Follows your phone or computer.',
};

/** A small drawing of the app in one look: the wallpaper, the sidebar of glass and the page with two cards. */
function LookPreview({ look }) {
  return (
    <span className="hj-look-preview" data-look={look} aria-hidden>
      <span className="hj-look-preview-side" />
      <span className="hj-look-preview-page">
        <i />
        <i />
      </span>
    </span>
  );
}

/**
 * One choice in a set where exactly one is chosen: a real radio input (so the arrow keys move between choices and a
 * screen reader says "2 of 4"), drawn as a card.
 */
function Choice({ name, value, checked, onChoose, label, hint, children, className = '' }) {
  return (
    <label className={`hj-choice ${className}`} data-checked={checked || undefined}>
      <input type="radio" name={name} value={value} checked={checked} onChange={() => onChoose(value)} />
      {children}
      <span className="hj-choice-label">
        {label}
        {checked ? <IconCheck size={14} stroke={2.4} aria-hidden /> : null}
      </span>
      {hint ? <span className="hj-choice-hint">{hint}</span> : null}
    </label>
  );
}

/**
 * Appearance (My profile): how Empora looks for this person on this device. The look (light, dark, pitch black or the
 * device's), the accent colour, and the background behind the glass: a built-in one or a picture of their own. All of
 * it is kept in this browser (lib/appearance): nothing is sent to the server, and nobody else's view changes.
 */
export default function AppearancePage() {
  const { prefs, update, pictureUrl, choosePicture, removePicture } = useAppearance();
  const [look, setLook] = useLook();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState(null);
  const dark = look === 'dark' || look === 'black';

  const pick = async (file) => {
    if (!file) return;
    setBusy(true);
    setProblem(await choosePicture(file));
    setBusy(false);
  };

  const backgrounds = [
    {
      value: 'auto',
      label: 'Automatic',
      hint: 'Clear sky; plain in pitch black.',
      style: { background: dark ? WALLPAPERS[0].dark : WALLPAPERS[0].light },
    },
    { value: 'none', label: 'None', hint: 'The plain page colour.', style: { background: 'var(--hj-wallpaper-plain)' } },
    ...WALLPAPERS.map((w) => ({ value: w.id, label: w.label, style: { background: dark ? w.dark : w.light } })),
    ...(pictureUrl
      ? [{ value: 'custom', label: 'My picture', style: { background: `url("${pictureUrl}") center / cover no-repeat` } }]
      : []),
  ];

  return (
    <Stack gap="lg">
      <PageHeader title="Appearance" subtitle="How Empora looks for you on this device. Nobody else's view changes." />

      <Paper withBorder p="lg">
        <SectionTitle hint="Pitch black is the dark look with a true black page.">Look</SectionTitle>
        <div className="hj-choices hj-choices-looks" role="radiogroup" aria-label="Look">
          {LOOKS.map((l) => (
            <Choice
              key={l.value}
              name="look"
              value={l.value}
              checked={look === l.value}
              onChoose={setLook}
              label={l.label}
              hint={LOOK_HINT[l.value]}
            >
              <LookPreview look={l.value} />
            </Choice>
          ))}
        </div>
      </Paper>

      <Paper withBorder p="lg">
        <SectionTitle hint="Nepali dates are the default. Choose English, or both with the English date in brackets.">Dates</SectionTitle>
        <SegmentedControl
          aria-label="Dates"
          value={prefs.dateDisplay}
          onChange={(v) => update({ dateDisplay: v })}
          data={[
            { value: 'bs', label: 'Nepali (BS)' },
            { value: 'ad', label: 'English (AD)' },
            { value: 'both', label: 'Both' },
          ]}
        />
      </Paper>

      <Paper withBorder p="lg">
        <SectionTitle hint="Some HR menu items are for features Empora has not built yet. They are marked “planned”. Show them to preview what is coming.">
          Menu
        </SectionTitle>
        <Switch
          checked={prefs.showPlanned}
          onChange={(e) => update({ showPlanned: e.currentTarget.checked })}
          label="Show planned features"
          description="Off keeps the HR menu to the features that work today."
        />
      </Paper>

      <Paper withBorder p="lg">
        <SectionTitle hint="The colour of the main button, links and what is selected. Status colours (green, orange, red) never change.">
          Accent colour
        </SectionTitle>
        <div className="hj-choices hj-choices-accents" role="radiogroup" aria-label="Accent colour">
          {ACCENTS.map((a) => (
            <Choice
              key={a.value}
              className="hj-choice-accent"
              name="accent"
              value={a.value}
              checked={prefs.accent === a.value}
              onChoose={(v) => update({ accent: v })}
              label={a.label}
            >
              <span className="hj-accent-dot" style={{ background: accentSwatch(a.value) }} aria-hidden />
            </Choice>
          ))}
        </div>
      </Paper>

      <Paper withBorder p="lg">
        <SectionTitle hint="What shows behind the sidebar and the toolbar. Pages themselves stay solid, so text is always easy to read.">
          Background
        </SectionTitle>
        <div className="hj-choices hj-choices-backgrounds" role="radiogroup" aria-label="Background">
          {backgrounds.map((b) => (
            <Choice
              key={b.value}
              name="background"
              value={b.value}
              checked={prefs.wallpaper === b.value}
              onChoose={(v) => update({ wallpaper: v })}
              label={b.label}
              hint={b.hint}
            >
              <span className="hj-wallpaper-thumb" style={b.style} aria-hidden />
            </Choice>
          ))}
        </div>

        <Stack gap="sm" mt="lg" pt="lg" style={{ borderTop: '1px solid var(--hj-line-soft)' }}>
          <div>
            <Text fw={600} size="sm">
              Your own picture
            </Text>
            <Text size="sm" c="dimmed">
              A JPEG, PNG, WebP or AVIF up to 20 MB. It stays in this browser and is never uploaded; Empora makes a smaller copy and drops
              any location stored in the file.
            </Text>
          </div>
          {problem ? (
            <Alert role="alert" color="orange" variant="light" icon={<IconAlertCircle size={18} stroke={1.8} />}>
              {problem}
            </Alert>
          ) : null}
          <Group gap="xs">
            <FileButton onChange={pick} accept={PICTURE_TYPES.join(',')}>
              {(props) => (
                <Button {...props} variant="default" loading={busy} leftSection={<IconPhoto size={16} stroke={1.7} />}>
                  {pictureUrl ? 'Choose another picture' : 'Choose a picture'}
                </Button>
              )}
            </FileButton>
            {pictureUrl ? (
              <Button
                variant="subtle"
                color="red"
                leftSection={<IconTrash size={16} stroke={1.7} />}
                onClick={async () => {
                  setProblem(null);
                  await removePicture();
                }}
              >
                Remove my picture
              </Button>
            ) : null}
          </Group>
          {pictureUrl && prefs.wallpaper === 'custom' ? (
            <div className="hj-appearance-sliders">
              <div>
                <Text size="sm" fw={500} id="soften-label">
                  Soften
                </Text>
                <Text size="xs" c="dimmed" mb={8}>
                  Lays the page colour over the picture, so the menu stays easy to read.
                </Text>
                <Slider
                  aria-labelledby="soften-label"
                  value={prefs.soften}
                  onChange={(v) => update({ soften: v })}
                  min={0}
                  max={80}
                  step={5}
                  label={(v) => `${v}%`}
                />
              </div>
              <div>
                <Text size="sm" fw={500} id="blur-label">
                  Blur
                </Text>
                <Text size="xs" c="dimmed" mb={8}>
                  Blurs the picture a little, like frosted glass.
                </Text>
                <Slider
                  aria-labelledby="blur-label"
                  value={prefs.blur}
                  onChange={(v) => update({ blur: v })}
                  min={0}
                  max={40}
                  step={2}
                  label={(v) => `${v} px`}
                />
              </div>
            </div>
          ) : null}
        </Stack>
      </Paper>

      <Text size="sm" c="dimmed">
        These choices are kept in this browser only. Sign in on another phone or computer and you choose again there.
      </Text>
    </Stack>
  );
}
