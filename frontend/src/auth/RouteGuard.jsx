import { Navigate, Outlet } from 'react-router-dom';
import { NotAvailable, PageLoader } from '../components/feedback';
import { useFeatures } from '../lib/features';
import { accessContext, allows, guardFor } from '../lib/navigation';
import { useAuth } from './AuthProvider';
import { useCompanies } from './CompaniesProvider';

/**
 * The guard on an address, from lib/navigation ROUTE_GUARDS: the same table the sidebar, the hubs and the company
 * switcher read, so a link is shown exactly when its page opens. `path` is the route's base address.
 *
 * - Wrong role: a "not available" page that names the roles that can open it, with the way home.
 * - No employee record on a self-service page: says so, with the way home.
 * - Module switched off, or no group access: back to the landing page.
 */
export function RouteGuard({ path, children }) {
  const { user } = useAuth();
  const { on, loaded } = useFeatures();
  const { access, loading } = useCompanies();
  const rule = guardFor(path);
  const ctx = accessContext(user, on, access);
  if (rule.group) {
    if (loading) return <PageLoader />;
    if (!allows({ group: rule.group }, ctx)) return <Navigate to="/" replace />;
  }
  if (rule.roles?.length && !allows({ roles: rule.roles }, ctx)) return <NotAvailable reason="role" roles={rule.roles} />;
  if (rule.employee && !ctx.employee) return <NotAvailable reason="employee" />;
  if (rule.features?.length && loaded && !allows({ features: rule.features }, ctx)) return <Navigate to="/" replace />;
  return children ?? <Outlet />;
}
