"""The indexes that per-employee and per-request reads rely on (DB-008, migration 0044) exist on the columns they serve."""
import pytest

from tests.support.sql import rows

EXPECTED = {
    'approval_action_instance_idx': ('approval_action', '(instance_id)'),
    'payroll_input_run_employee_idx': ('payroll_input', '(run_id, employee_id)'),
    'payslip_employee_idx': ('payslip', '(employee_id)'),
    'employee_assignment_manager_idx': ('employee_assignment', '(manager_id) WHERE (manager_id IS NOT NULL)'),
    'notification_outbox_employee_idx': ('notification_outbox', '(employee_id) WHERE (employee_id IS NOT NULL)'),
}


@pytest.mark.django_db
def test_the_hot_path_indexes_exist():
    found = {r['indexname']: (r['tablename'], r['indexdef'].split(' USING btree ', 1)[-1])
             for r in rows("SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' "
                           "AND indexname = ANY(%s)", [list(EXPECTED)])}
    assert found == EXPECTED
