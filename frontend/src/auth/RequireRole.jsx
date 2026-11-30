import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { NotAvailable, PageLoader } from '../components/feedback';
import { useAuth } from './AuthProvider';
import { gateFor } from './gates';

/**
 * Route guard: signed in, password changed, two-step sign-in set up when the company requires it, self-onboarding
 * done when it is pending (auth/gates), and (optionally) one of the roles. Admin passes every role check. Pages inside the app use RouteGuard (lib/navigation) for roles.
 */
export function RequireRole({ roles }) {
  const { user, loading, hasRole, endReason } = useAuth();
  const loc = useLocation();
  if (loading) return <PageLoader />;
  // Back to the same page after signing in, with its filters (the query string) and anchor (UX-014).
  if (!user) return <Navigate to="/login" replace state={{ from: `${loc.pathname}${loc.search}${loc.hash}`, reason: endReason }} />;
  const gate = gateFor(user);
  if (gate && loc.pathname !== gate) return <Navigate to={gate} replace />;
  if (roles && roles.length && !hasRole(...roles)) return <NotAvailable reason="role" roles={roles} />;
  return <Outlet />;
}
