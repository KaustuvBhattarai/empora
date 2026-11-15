"""
Scoping guardrails (WP9; docs/security/remediation/WP9-scoping.md).

SEC-A-17: `filter(manager_id=user.employee_id)` becomes `manager_id IS NULL` when the account has no employee link, so
an unlinked manager account was treated as the manager of everyone without one. This check reads the code: wherever
a nullable link to an employee (manager, hiring manager, department head, ...) is compared with someone's
`employee_id`, the function must first test that the employee id is there (`if not user.employee_id: ...`,
`user.employee_id and ...`), or be listed below with the reason it is safe.
"""
import ast
from pathlib import Path

from django.apps import apps

from hajiri.db.models import Employee

ROOT = Path(__file__).resolve().parents[2] / 'hajiri'
QUERY_CALLS = {'filter', 'exclude', 'get', 'Q', 'get_or_create', 'update_or_create'}
LOOKUPS = {'exact', 'iexact', 'in'}
# Reviewed comparisons whose guard is elsewhere: {(path under hajiri/, function): why it is safe}.
ALLOWED: dict[tuple[str, str], str] = {}


def nullable_links() -> set[str]:
    """Nullable links to an employee other than the record's own subject (`employee`), by field and column name."""
    out = set()
    for m in apps.get_models():
        for f in m._meta.concrete_fields:
            if f.is_relation and f.related_model is Employee and f.null and f.name != 'employee':
                out |= {f.name, f.attname}
    return out


def _guards(fn: ast.AST, base: str) -> bool:
    """The function tests `<base>.employee_id` itself (an if, a boolean expression, an assert or a `not`)."""
    target = f'{base}.employee_id'
    for n in ast.walk(fn):
        tests = []
        if isinstance(n, (ast.If, ast.IfExp, ast.While, ast.Assert)):
            tests.append(n.test)
        elif isinstance(n, ast.BoolOp):
            tests.extend(n.values)
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            tests.append(n.operand)
        for t in tests:
            if any(isinstance(x, ast.Attribute) and ast.unparse(x) == target for x in ast.walk(t)):
                return True
    return False


def comparisons() -> list[dict]:
    links = nullable_links()
    found = []
    for path in sorted(ROOT.rglob('*.py')):
        if 'migrations' in path.parts:
            continue
        tree = ast.parse(path.read_text(), filename=str(path))
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for call in ast.walk(fn):
                if not isinstance(call, ast.Call):
                    continue
                name = getattr(call.func, 'attr', None) or getattr(call.func, 'id', None)
                if name not in QUERY_CALLS:
                    continue
                for k in call.keywords:
                    v = k.value
                    if not (k.arg and isinstance(v, ast.Attribute) and v.attr == 'employee_id'):
                        continue
                    parts = [p for p in k.arg.split('__') if p not in LOOKUPS]
                    if parts and parts[-1] in links:
                        found.append({'where': f'{path.relative_to(ROOT)}:{call.lineno}', 'path': str(path.relative_to(ROOT)),
                                      'function': fn.name, 'base': ast.unparse(v.value), 'guarded': _guards(fn, ast.unparse(v.value)),
                                      'filter': f'{k.arg}={ast.unparse(v)}'})
    return found


def test_the_scan_knows_the_nullable_links_and_finds_the_known_comparisons():
    links = nullable_links()
    assert {'manager_id', 'hiring_manager_id', 'manager_employee_id'} <= links and 'employee_id' not in links
    seen = {(c['path'], c['function']) for c in comparisons()}
    assert ('reports/people.py', 'people_in_scope') in seen          # SEC-A-17, now guarded


def test_no_nullable_link_is_compared_with_an_employee_id_that_may_be_missing():
    unguarded = [c for c in comparisons() if not c['guarded'] and (c['path'], c['function']) not in ALLOWED]
    assert unguarded == [], (
        'these compare a nullable employee link with an employee id that can be None (it becomes IS NULL): test the '
        'employee id first, or add a reviewed entry to ALLOWED')


def test_every_allowed_entry_is_still_needed():
    seen = {(c['path'], c['function']) for c in comparisons() if not c['guarded']}
    assert set(ALLOWED) <= seen
