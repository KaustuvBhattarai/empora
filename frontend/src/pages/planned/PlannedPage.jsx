import { IconTool } from '@tabler/icons-react';
import { Navigate, useParams } from 'react-router-dom';
import { EmptyState } from '../../components/EmptyState';
import { PageHeader } from '../../components/PageHeader';
import { useAccess } from '../../lib/useAccess';
import { canOpenEntry, plannedEntry } from '../../lib/rigoNav';

/**
 * A screen of the HR menu that Hajiri does not have yet (lib/rigoNav): it keeps its place in the menu, under Rigo's
 * name, and says what it will do. The real page replaces it when it is built. Internal plan item numbers and roadmap
 * phases are not shown to the people using Hajiri (UX-007); they stay in the menu data for the team.
 */
export default function PlannedPage() {
  const { id } = useParams();
  const ctx = useAccess();
  const e = plannedEntry(id);
  if (!e || !canOpenEntry(e, ctx)) return <Navigate to="/" replace />;
  return (
    <>
      <PageHeader title={e.item.label} subtitle={e.item.desc} />
      <EmptyState
        icon={<IconTool size={22} stroke={1.6} aria-hidden />}
        title={e.item.notPlanned ? 'Not in Hajiri' : 'Not in Hajiri yet'}
        hint={e.item.notPlanned ? e.item.notPlanned : 'This screen is planned. It will open here once it is built.'}
      />
    </>
  );
}
