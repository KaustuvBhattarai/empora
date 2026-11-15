import { useCallback, useEffect, useMemo } from 'react';
import { useAuth } from '../auth/AuthProvider';
import { useCompanies } from '../auth/CompaniesProvider';
import { useFeatures } from './features';
import { accessContext, canOpen } from './navigation';

/** The signed-in person's access facts (roles, employee link, module switches, group rights) for lib/navigation. */
export function useAccess() {
  const { user } = useAuth();
  const { on } = useFeatures();
  const { access } = useCompanies();
  return useMemo(() => accessContext(user, on, access), [user, on, access]);
}

/**
 * `canOpen(path)` for this person: the same rule as the menu and the route guards. Pages use it before showing a
 * link, so nobody is sent to "not available" (audit 03 NAV-5).
 */
export function useCanOpen() {
  const ctx = useAccess();
  return useCallback((path) => canOpen(path, ctx), [ctx]);
}

/**
 * Sets the browser tab title: "Approvals · Hajiri" (audit 03 NAV-10). Without a title it leaves the one the layout set
 * from the menu.
 */
export function useDocumentTitle(title, deps = []) {
  useEffect(() => {
    if (typeof document === 'undefined' || !title) return;
    document.title = `${title} · Hajiri`;
  }, [title, ...deps]); // eslint-disable-line react-hooks/exhaustive-deps
}
