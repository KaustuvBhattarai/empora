import { Button, Checkbox, Group, Modal, SimpleGrid, Stack, Text } from '@mantine/core';
import { IconPrinter } from '@tabler/icons-react';
import { useState } from 'react';
import { CV_DEFAULT, CV_SECTIONS, loadSections, saveSections, snapshotUrl } from '../../lib/cvSnapshot';
import { EmployeePicker } from '../EmployeePicker';

/**
 * Rigo's Employee CV: pick the person (this record's, or another) and the sections, then open the printable page.
 * The section choice stays for the next person.
 */
export function CvSnapshotButton({ employeeId }) {
  const [open, setOpen] = useState(false);
  const [person, setPerson] = useState(employeeId);
  const [sections, setSections] = useState(loadSections);
  const show = () => {
    setPerson(employeeId);
    setSections(loadSections());
    setOpen(true);
  };
  const go = () => {
    saveSections(sections);
    window.open(snapshotUrl(person, sections), '_blank', 'noopener');
    setOpen(false);
  };
  return (
    <>
      <Button variant="default" leftSection={<IconPrinter size={16} stroke={1.6} />} onClick={show}>
        CV
      </Button>
      <Modal opened={open} onClose={() => setOpen(false)} title={<Text fw={600}>Employee CV</Text>} size="lg" centered>
        <Stack gap="md">
          <EmployeePicker value={person} onChange={(v) => setPerson(v ?? employeeId)} status="all" />
          <Checkbox.Group
            label="Sections"
            description="Choose what the CV includes. Your choice is kept for the next person."
            value={sections}
            onChange={setSections}
          >
            <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs" mt="xs">
              {CV_SECTIONS.map((s) => (
                <Checkbox key={s.value} value={s.value} label={s.label} />
              ))}
            </SimpleGrid>
          </Checkbox.Group>
          <Text size="xs" c="dimmed">
            ID numbers stay masked. Each CV you open is recorded in the person’s audit.
          </Text>
          <Group justify="space-between">
            <Button variant="subtle" color="gray" onClick={() => setSections([...CV_DEFAULT])}>
              Reset
            </Button>
            <Group gap="sm">
              <Button variant="default" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button onClick={go} disabled={!person || !sections.length}>
                Open CV
              </Button>
            </Group>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}
