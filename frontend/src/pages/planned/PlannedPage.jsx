import { IconTool } from '@tabler/icons-react';
import { Navigate, useParams } from 'react-router-dom';
import { EmptyState } from '../../components/EmptyState';
import { PageHeader } from '../../components/PageHeader';
import { useAccess } from '../../lib/useAccess';
import { canOpenEntry, plannedEntry, planItem } from '../../lib/rigoNav';

const PHASE = {
  0: 'Phase 0, fixes to what Hajiri gets wrong today',
  '1A': 'Phase 1, HKU go-live (loading Rigo data)',
  '1B': 'Phase 1, HKU go-live (Hulas rules)',
  '1C': 'Phase 1, HKU go-live (statutory and month-end outputs)',
  2: 'Phase 2, daily parity',
  3: 'Phase 3, features unused at Hulas',
};

/**
 * A screen of the HR menu that Hajiri does not have yet (lib/rigoNav): it keeps its place in the menu, under Rigo's
 * name, and says what it will do and which plan item builds it. The real page replaces it when that item is built.
 */
export default function PlannedPage() {
  const { id } = useParams();
  const ctx = useAccess();
  const e = plannedEntry(id);
  if (!e || !canOpenEntry(e, ctx)) return <Navigate to="/" replace />;
  const plan = planItem(e.item.plan);
  return (
    <>
      <PageHeader title={e.item.label} subtitle={e.item.desc} />
      <EmptyState
        icon={<IconTool size={22} stroke={1.6} aria-hidden />}
        title={e.item.notPlanned ? 'Not in Hajiri' : 'Not in Hajiri yet'}
        hint={
          e.item.notPlanned
            ? e.item.notPlanned
            : plan
              ? `This screen is planned as ${plan.id}, ${plan.title} (${PHASE[plan.phase] ?? `phase ${plan.phase}`}). It will open here once it is built.`
              : 'This screen is planned. It will open here once it is built.'
        }
      />
    </>
  );
}
