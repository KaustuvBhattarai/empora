import { Button, Group, Modal, Radio, Select, Stack, Switch, Text, Textarea, TextInput } from '@mantine/core';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { payroll as payApi } from '../../api';
import { festival } from '../../api/festival';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { BsMonthPicker } from '../BsDatePicker';
import { addOnBody, addOnProblem, TAX_CHOICES } from './addOnPay';

/**
 * Rigo's New add-on pay (PP-15): a name, the related month, a note, "Show this add-on in payslip" and how the tax is
 * recovered. A festival rule can calculate the festival allowance; other heads are entered or imported in the run.
 * The month and a projected month's reason are shared with the pay runs page.
 */
export function AddOnPaySheet({ opened, onClose, ym, onYm, override, overrideMissing, projectedSlot }) {
  const nav = useNavigate();
  const [name, setName] = useState('');
  const [note, setNote] = useState('');
  const [show, setShow] = useState(true);
  const [tax, setTax] = useState('distribute');
  const [rule, setRule] = useState(null);
  const [busy, setBusy] = useState(false);
  const rules = useQuery(() => (opened ? festival.rules() : Promise.resolve(null)), [opened]);
  const ruleOptions = (rules.data?.rules ?? []).filter((r) => r.active).map((r) => ({ value: r.id, label: r.name }));
  const problem = addOnProblem({ name, overrideMissing });
  const create = async () => {
    setBusy(true);
    try {
      const p = await payApi.createPeriod(ym.year, ym.month, override);
      const r = await payApi.createRun(
        addOnBody({ periodId: p.period.id, name, note, showOnPayslip: show, taxRecovery: tax, festivalRuleId: rule, override }),
      );
      toast.ok(`${name.trim()} created. Enter or import its amounts, then calculate.`);
      onClose();
      nav(`/payroll/runs/${r.id}`);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title="New add-on pay" centered size="lg">
      <Stack>
        <TextInput
          label="Add-on pay"
          description="The name lists, payslips and reports show."
          placeholder="Dashain Bonus"
          value={name}
          maxLength={120}
          onChange={(e) => setName(e.currentTarget.value)}
          required
        />
        <BsMonthPicker label="Related month" value={ym} onChange={onYm} />
        {projectedSlot}
        <Textarea label="Note" autosize minRows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.currentTarget.value)} />
        <Switch
          label="Show this add-on in payslip"
          description="Off: employees do not see these payslips, but the pay still counts in their tax and tax certificate."
          checked={show}
          onChange={(e) => setShow(e.currentTarget.checked)}
        />
        <Select
          label="Festival allowance"
          description="Calculated: each eligible employee's estimate under the rule is entered as the festival allowance."
          placeholder="None, amounts entered or imported"
          clearable
          value={rule}
          onChange={setRule}
          data={ruleOptions}
        />
        <Radio.Group label="Additional tax recovery" value={tax} onChange={setTax}>
          <Stack gap="xs" mt={6}>
            {TAX_CHOICES.map((c) => (
              <Radio key={c.value} value={c.value} label={c.label} description={c.hint} />
            ))}
          </Stack>
        </Radio.Group>
        {problem && name ? (
          <Text size="sm" c="dimmed">
            {problem}
          </Text>
        ) : null}
        <Group justify="flex-end" mt="xs">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} onClick={create} disabled={Boolean(problem)}>
            Create add-on pay
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
