import { SegmentedControl, Skeleton } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import { IconLock, IconSitemap } from '@tabler/icons-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { attendanceTools } from '../../api/attendanceTools';
import { people } from '../../api/people';
import { useCompanies } from '../../auth/CompaniesProvider';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/feedback';
import { PageHeader } from '../../components/PageHeader';
import { PersonCardModal } from '../../components/people/PersonCardModal';
import { todayNpt } from '../../lib/format';
import { PHONE } from '../../lib/media';
import { useQuery } from '../../lib/useQuery';
import { OrgCanvas } from './orgchart/OrgCanvas';
import { OrgList } from './orgchart/OrgList';
import { ancestors, buildTree, expandToLevel, focusSet, visibleIds, withPathTo } from './orgchart/tree';
import './orgchart/orgchart.css';

const NONE = [];
/** The most cards the first view opens: the deepest level that stays under this is the starting one. */
const FIRST_VIEW_MAX = 80;

/** Development only (?demo=1500): a made-up company of that size, so the chart can be tried without a server. */
async function loadDemo(n) {
  const { makeFixture, makeOpenRoles } = await import('./orgchart/fixture');
  const nodes = makeFixture(n);
  return { nodes, openRoles: makeOpenRoles(nodes, Math.min(6, Math.ceil(n / 10))), chartAllowed: true };
}
const DEMO_KINDS = ['leave', 'travel', 'wfh', 'field'];

function options(nodes, idKey, nameKey) {
  const seen = new Map();
  for (const n of nodes) {
    const label = n[nameKey];
    if (!label) continue;
    const value = String(n[idKey] ?? label);
    if (!seen.has(value)) seen.set(value, label);
  }
  return [...seen].map(([value, label]) => ({ value, label })).sort((a, b) => a.label.localeCompare(b.label));
}

/** Who reports to whom: a node view of the whole company (or a list), from each person's current manager. */
export default function OrgChartPage() {
  const nav = useNavigate();
  const [params, setParams] = useSearchParams();
  const demo = import.meta.env.DEV ? Math.min(5000, Math.max(0, Number(params.get('demo')) || 0)) : 0;
  const view = params.get('view') === 'list' ? 'list' : 'chart';
  const focus = params.get('focus');
  const phone = useMediaQuery(PHONE, false, { getInitialValueInEffect: false });
  const { active } = useCompanies();

  const q = useQuery(() => (demo ? loadDemo(demo) : people.orgChart()), [demo]);
  const nodes = q.data?.nodes ?? NONE;
  const openRoles = q.data?.openRoles?.length ? q.data.openRoles : null;
  const allowed = q.data?.chartAllowed !== false;
  const tree = useMemo(() => buildTree(nodes), [nodes]);

  const setParam = useCallback(
    (changes) =>
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          for (const [k, v] of Object.entries(changes)) {
            if (v == null) next.delete(k);
            else next.set(k, v);
          }
          return next;
        },
        { replace: true },
      ),
    [setParams],
  );

  // ---------------------------------------------------------------- what is open
  const firstLevel = useMemo(() => {
    for (const level of [Infinity, 3, 2]) if (visibleIds(tree, expandToLevel(tree, level)).length <= FIRST_VIEW_MAX) return level;
    return 1;
  }, [tree]);
  const focused = focus && tree.byId.has(focus) ? focus : null;
  const [expandedState, setExpanded] = useState(null);
  const [levelState, setLevel] = useState(null);
  const expanded = useMemo(
    () => expandedState ?? (focused ? focusSet(tree, focused) : expandToLevel(tree, firstLevel)),
    [expandedState, focused, tree, firstLevel],
  );
  const level = levelState ?? (expandedState == null && !focused ? firstLevel : null);
  const expandedRef = useRef(expanded);
  expandedRef.current = expanded;

  const [selected, setSelected] = useState(null);
  const [open, setOpen] = useState(null);
  const [request, setRequest] = useState(null);
  const ask = useCallback((r) => setRequest((p) => ({ ...r, n: (p?.n ?? 0) + 1 })), []);

  // Arriving with ?focus=: that person's chain and team are open, and the view flies to them.
  useEffect(() => {
    if (!focused) return;
    setSelected(focused);
    ask({ kind: 'fly', id: focused, pulse: true });
  }, [focused, ask]);

  const onToggle = useCallback((id) => {
    setExpanded(() => {
      const s = new Set(expandedRef.current);
      if (s.has(id)) s.delete(id);
      else s.add(id);
      return s;
    });
    setLevel(null);
  }, []);
  const pick = useCallback(
    (id) => {
      const next = withPathTo(tree, expandedRef.current, id);
      if (next.size !== expandedRef.current.size) {
        setExpanded(next);
        setLevel(null);
      }
      setSelected(id);
      ask({ kind: 'fly', id, pulse: true });
    },
    [tree, ask],
  );
  const showLevel = (l) => {
    setExpanded(expandToLevel(tree, l));
    setLevel(l);
    if (focus) setParam({ focus: null });
    ask({ kind: 'fit' });
  };
  const clearFocus = () => {
    setExpanded(null);
    setLevel(null);
    setSelected(null);
    setParam({ focus: null });
    ask({ kind: 'fit' });
  };
  const showInChart = (id) => {
    setOpen(null);
    setExpanded(null);
    setLevel(null);
    setParam({ focus: id, view: null });
    if (id === focus) {
      setSelected(id);
      ask({ kind: 'fly', id, pulse: true });
    }
  };

  // ---------------------------------------------------------------- filters
  const units = useMemo(() => options(nodes, 'org_unit_id', 'unit_name'), [nodes]);
  const branches = useMemo(() => options(nodes, 'branch_id', 'branch_name'), [nodes]);
  const [unit, setUnit] = useState(null);
  const [branch, setBranch] = useState(null);
  const matchesFor = useCallback(
    (u, b) => {
      if (!u && !b) return null;
      const out = new Set();
      for (const n of tree.byId.values()) {
        if (u && String(n.org_unit_id ?? n.unit_name) !== u) continue;
        if (b && String(n.branch_id ?? n.branch_name) !== b) continue;
        out.add(n.id);
      }
      return out;
    },
    [tree],
  );
  const matches = useMemo(() => matchesFor(unit, branch), [matchesFor, unit, branch]);
  const filter = (u, b) => {
    setUnit(u);
    setBranch(b);
    const m = matchesFor(u, b);
    if (m?.size) {
      const s = new Set(expandedRef.current);
      for (const id of m) for (const a of ancestors(tree, id)) s.add(a);
      setExpanded(s);
      setLevel(null);
      ask({ kind: 'fit', keys: [...m] });
    }
  };

  // ---------------------------------------------------------------- who is out today (loaded after the chart)
  const [away, setAway] = useState(null);
  useEffect(() => {
    if (!q.data || !allowed || !nodes.length) return undefined;
    if (demo) {
      setAway(new Map(nodes.filter((_, i) => i % 17 === 5).map((n, i) => [n.id, { kind: DEMO_KINDS[i % 4], detail: null }])));
      return undefined;
    }
    let alive = true;
    const t = setTimeout(() => {
      attendanceTools
        .whosOut(1)
        .then((r) => {
          if (!alive) return;
          const days = r?.days ?? [];
          const today = days.find((d) => d.date === todayNpt()) ?? null;
          setAway(new Map((today?.people ?? []).map((p) => [String(p.employeeId), { kind: p.kind, detail: p.detail ?? null }])));
        })
        .catch(() => undefined);
    }, 500);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [q.data, allowed, nodes, demo]);

  // ---------------------------------------------------------------- the page
  const company = active?.name?.trim() || (demo ? 'Empora' : '');
  const headline =
    nodes.length && allowed ? (
      <span className="oc-headline">
        {company ? `${company} · ` : ''}
        <span className="num">{nodes.length.toLocaleString('en')}</span> {nodes.length === 1 ? 'person' : 'people'}
      </span>
    ) : undefined;
  const switcher = (
    <SegmentedControl
      size="xs"
      value={view}
      onChange={(v) => setParam({ view: v === 'list' ? 'list' : null })}
      data={[
        { value: 'chart', label: 'Chart' },
        { value: 'list', label: 'List' },
      ]}
      aria-label="View"
    />
  );

  let body;
  if (q.loading && !q.data) body = <ChartSkeleton />;
  else if (q.error) body = <ErrorState error={q.error} title="Could not load the org chart" onRetry={() => void q.reload()} />;
  else if (!allowed)
    body = (
      <EmptyState
        icon={<IconLock size={20} stroke={1.6} />}
        title="The org chart isn't shared with you"
        hint="Your company shows the whole chart to some people only. Your manager and your own team are still on your profile."
      />
    );
  else if (!tree.roots.length)
    body = (
      <EmptyState
        icon={<IconSitemap size={20} stroke={1.6} />}
        title="No reporting lines yet"
        hint="Set each employee's manager on their record and the chart builds itself."
      />
    );
  else if (view === 'list') body = <OrgList tree={tree} onOpen={setOpen} switcher={switcher} />;
  else
    body = (
      <OrgCanvas
        tree={tree}
        expanded={expanded}
        openRoles={openRoles}
        selected={selected}
        matches={matches}
        whosOut={away}
        request={request}
        title={company ? `${company} · Org chart` : 'Org chart'}
        onToggle={onToggle}
        onSelect={setSelected}
        onOpen={setOpen}
        onOpenRole={() => nav('/hiring/requisitions')}
        controls={{
          phone,
          tree,
          onPick: pick,
          units,
          branches,
          unit,
          branch,
          onUnit: (u) => filter(u, branch),
          onBranch: (b) => filter(unit, b),
          matchCount: matches?.size ?? 0,
          focusName: focused ? tree.byId.get(focused)?.name_en : null,
          onClearFocus: clearFocus,
          level,
          onLevel: showLevel,
          onView: (v) => setParam({ view: v === 'list' ? 'list' : null }),
        }}
      />
    );

  return (
    <>
      <PageHeader title="Org chart" subtitle={headline} />
      {body}
      <PersonCardModal
        id={open}
        onClose={() => setOpen(null)}
        onShowInChart={allowed ? showInChart : undefined}
        portalTarget={typeof document !== 'undefined' ? document.fullscreenElement : null}
      />
    </>
  );
}

/** The chart's shape while it loads: a stage with a manager and three reports, softly pulsing. */
function ChartSkeleton() {
  return (
    <div className="oc-stage oc-skeleton" aria-busy="true" aria-live="polite">
      <span className="hj-visually-hidden">Loading the org chart…</span>
      <div className="oc-skel-row">
        <Skeleton className="oc-skel-card" data-root radius={16} />
      </div>
      <div className="oc-skel-row">
        <Skeleton className="oc-skel-card" radius={16} />
        <Skeleton className="oc-skel-card" radius={16} />
        <Skeleton className="oc-skel-card" radius={16} />
      </div>
    </div>
  );
}
