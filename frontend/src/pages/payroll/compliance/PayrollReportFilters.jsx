import { Button, Chip, Group, Select } from '@mantine/core';
import { EmployeePicker } from '../../../components/EmployeePicker';
import { activeFilterCount, fyOptions, monthOptions, monthValue } from '../../../lib/payrollReports';

const W = 190;

/**
 * The filter bar every payroll report shares (Rigo's filter bars): a processed pay month or a fiscal year with locked
 * payslips, then unit, branch, department, level, status and bank (the placement saved with each payslip), the employee
 * group and one employee. `uses` names the filters this report shows; `children` adds the report's own (a view, a run).
 */
export function PayrollReportFilters({ uses, filters, setFilters, periods, options, month, fy, range, children }) {
  const has = (k) => uses.includes(k);
  const set = (k) => (v) => setFilters({ [k]: v ?? '' });
  const opts = options ?? {};
  const list = (rows) => (rows ?? []).map((r) => (typeof r === 'string' ? { value: r, label: r } : { value: r.id, label: r.name }));
  const narrowed = activeFilterCount(filters, uses);
  return (
    <Group gap="sm" align="flex-end" wrap="wrap">
      {has('month') ? (
        <Select
          label="Pay month"
          placeholder={monthOptions(periods).length ? undefined : 'No locked month yet'}
          data={monthOptions(periods)}
          value={month ? monthValue(month.year, month.month) : null}
          onChange={(v) => v && setFilters({ month: v })}
          allowDeselect={false}
          w={170}
        />
      ) : null}
      {has('range') ? (
        <>
          <Select
            label="Starting period"
            placeholder={monthOptions(periods).length ? undefined : 'No locked month yet'}
            data={monthOptions(periods)}
            value={range ? monthValue(range.from.year, range.from.month) : null}
            onChange={(v) => v && setFilters({ from: v })}
            allowDeselect={false}
            w={170}
          />
          <Select
            label="Ending period"
            placeholder={monthOptions(periods).length ? undefined : 'No locked month yet'}
            data={monthOptions(periods)}
            value={range ? monthValue(range.to.year, range.to.month) : null}
            onChange={(v) => v && setFilters({ to: v })}
            allowDeselect={false}
            w={170}
          />
        </>
      ) : null}
      {has('fy') ? (
        <Select
          label="Financial year"
          placeholder={fyOptions(periods).length ? undefined : 'No payroll yet'}
          data={fyOptions(periods)}
          value={fy ? String(fy) : null}
          onChange={(v) => v && setFilters({ fy: v })}
          allowDeselect={false}
          w={160}
        />
      ) : null}
      {children}
      {has('placement') ? (
        <>
          {opts.units?.length ? (
            <Select
              label="Unit"
              placeholder="All units"
              data={list(opts.units)}
              value={filters.businessUnit || null}
              onChange={set('businessUnit')}
              clearable
              searchable
              w={W}
            />
          ) : null}
          <Select
            label="Branch"
            placeholder="All branches"
            data={list(opts.branches)}
            value={filters.branchId || null}
            onChange={set('branchId')}
            clearable
            searchable
            w={W}
          />
          <Select
            label="Department"
            placeholder="All departments"
            data={list(opts.departments)}
            value={filters.orgUnitId || null}
            onChange={set('orgUnitId')}
            clearable
            searchable
            w={W}
          />
          {opts.levels?.length ? (
            <Select
              label="Level"
              placeholder="All levels"
              data={list(opts.levels)}
              value={filters.jobLevel || null}
              onChange={set('jobLevel')}
              clearable
              searchable
              w={150}
            />
          ) : null}
          {opts.categories?.length ? (
            <Select
              label="Status"
              placeholder="All statuses"
              data={list(opts.categories)}
              value={filters.workerCategoryId || null}
              onChange={set('workerCategoryId')}
              clearable
              searchable
              w={170}
            />
          ) : null}
          {opts.banks?.length && !has('bankpick') ? (
            <Select
              label="Bank"
              placeholder="All banks"
              data={list(opts.banks)}
              value={filters.bank || null}
              onChange={set('bank')}
              clearable
              searchable
              w={150}
            />
          ) : null}
        </>
      ) : null}
      {has('employee') ? (
        <EmployeePicker value={filters.employeeId || null} onChange={set('employeeId')} status="all" w={{ base: '100%', sm: 260 }} />
      ) : null}
      {has('group') ? (
        <Chip.Group value={filters.population || 'all'} onChange={(v) => setFilters({ population: v })}>
          <Group gap={6} wrap="wrap" pb={6} aria-label="Employee group">
            {[
              ['all', 'All'],
              ['active', 'Active'],
              ['retired', 'Retired'],
            ].map(([v, l]) => (
              <Chip key={v} value={v} size="sm" variant="light">
                {l}
              </Chip>
            ))}
          </Group>
        </Chip.Group>
      ) : null}
      {narrowed ? (
        <Button
          variant="subtle"
          color="gray"
          onClick={() =>
            setFilters({
              branchId: '',
              orgUnitId: '',
              jobLevel: '',
              workerCategoryId: '',
              bank: '',
              businessUnit: '',
              population: 'all',
              employeeId: '',
            })
          }
        >
          Clear filters
        </Button>
      ) : null}
    </Group>
  );
}
