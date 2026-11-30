import { Button, Group, SegmentedControl, Select, Stack, Text, TextInput } from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { IconPlus, IconSearch } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { settings as settingsApi } from '../../api';
import { lifecycle } from '../../api/lifecycle';
import { DataTable } from '../../components/DataTable';
import { SectionTitle } from '../../components/PageHeader';
import { toast } from '../../lib/toast';
import { todayNpt } from '../../lib/format';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { FacilityModal, blankFacility, facilityColumns, facilityFrom } from './EmployeeFacilities';

const ICON = { size: 16, stroke: 1.6 };
const VIEWS = ['current', 'history', 'all'];

/** Facilities to employees (Rigo's Core HR › Facilities): current ones, and history once the end date has passed. */
export function FacilitiesPanel() {
  const [f, setFilters] = useUrlFilters({ fview: 'current', fsearch: '', fbranch: '', funit: '' });
  const view = VIEWS.includes(f.fview) ? f.fview : 'current';
  const [searchInput, setSearchInput] = useState(f.fsearch);
  const [typed] = useDebouncedValue(searchInput, 300);
  useEffect(() => {
    if (typed !== f.fsearch) setFilters({ fsearch: typed });
  }, [typed]); // eslint-disable-line react-hooks/exhaustive-deps
  const params = {
    view,
    ...(f.fsearch.trim() ? { search: f.fsearch.trim() } : {}),
    ...(f.fbranch ? { branchId: f.fbranch } : {}),
    ...(f.funit ? { orgUnitId: f.funit } : {}),
  };
  const q = useQuery(() => lifecycle.facilities(params), [view, f.fsearch, f.fbranch, f.funit]);
  const branches = useQuery(() => settingsApi.branches(), []);
  const units = useQuery(() => settingsApi.orgUnits(), []);
  const [edit, setEdit] = useState(null);
  const filtered = !!(f.fsearch.trim() || f.fbranch || f.funit);
  const end = async (r) => {
    try {
      await lifecycle.updateFacility(r.id, { endDate: todayNpt() });
      toast.ok('Facility ended.');
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Stack gap="md">
      <SectionTitle
        hint="Facilities given to people: quarters, vehicles, cards and the like. One whose end date has passed moves to History."
        actions={
          <Button size="sm" leftSection={<IconPlus {...ICON} />} onClick={() => setEdit({ ...blankFacility(), employeeId: null })}>
            Add facility
          </Button>
        }
      >
        Facilities
      </SectionTitle>
      <Group gap="sm" wrap="wrap">
        <SegmentedControl
          aria-label="Which facilities"
          value={view}
          onChange={(v) => setFilters({ fview: v })}
          data={[
            { value: 'current', label: 'Current' },
            { value: 'history', label: 'History' },
            { value: 'all', label: 'All' },
          ]}
        />
        <Select
          aria-label="Branch"
          placeholder="All branches"
          clearable
          searchable
          value={f.fbranch || null}
          onChange={(v) => setFilters({ fbranch: v ?? '' })}
          data={(branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
          w={180}
        />
        <Select
          aria-label="Department"
          placeholder="All departments"
          clearable
          searchable
          value={f.funit || null}
          onChange={(v) => setFilters({ funit: v ?? '' })}
          data={(units.data?.orgUnits ?? []).map((u) => ({ value: u.id, label: u.name_en }))}
          w={200}
        />
        <TextInput
          placeholder="Search facility or person"
          aria-label="Search facilities"
          leftSection={<IconSearch {...ICON} />}
          value={searchInput}
          onChange={(e) => setSearchInput(e.currentTarget.value)}
          w={240}
        />
      </Group>
      <DataTable
        rows={q.data?.facilities ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        emptyTitle={filtered ? 'No facilities match these filters' : view === 'history' ? 'No ended facilities' : 'No facilities recorded'}
        emptyHint={filtered ? 'Clear the filters.' : 'Add a facility to record what a person has been given.'}
        columns={[
          {
            key: 'who',
            header: 'Employee',
            render: (r) => (
              <div>
                <Text size="sm" component={Link} to={`/employees/${r.employee_id}`}>
                  {r.employee_name}
                </Text>
                <Text size="xs" c="dimmed">
                  {[r.emp_code, r.department_name ?? r.branch_name].filter(Boolean).join(', ')}
                </Text>
              </div>
            ),
          },
          ...facilityColumns({ onEdit: (r) => setEdit(facilityFrom(r)), onEnd: end }),
        ]}
      />
      {edit ? <FacilityModal value={edit} withEmployee onClose={() => setEdit(null)} onSaved={() => q.reload()} /> : null}
    </Stack>
  );
}
