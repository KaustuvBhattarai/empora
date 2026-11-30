import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { auth as authApi, shifts as shiftsApi } from '../api';
import { setBsCalendar } from '../lib/bs-calendar';
import { onOnboardingRequired, onPasswordChangeRequired, onTwoFactorSetupRequired, onUnauthorized } from '../api/client';
import { security } from '../api/security';
import { announceSignOut, SIGNED_OUT_KEY } from '../lib/session';
/** The password was right and two-step sign-in is on: the code from the app completes the sign-in. */
const Ctx = createContext({
  user: null,
  loading: true,
  login: async () => {
    throw new Error('no provider');
  },
  loginWithCode: async () => {
    throw new Error('no provider');
  },
  completeTwoFactor: async () => {
    throw new Error('no provider');
  },
  logout: async () => undefined,
  endIdleSession: async () => undefined,
  refresh: async () => undefined,
  hasRole: () => false,
  endReason: null,
  session: null,
});

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  // Why the person was signed out when they did not do it themselves: 'idle' or 'expired' (the sign-in page says so).
  const [endReason, setEndReason] = useState(null);
  // The session's limits from the server ({ idleSeconds, expiresAt }), for the idle warning.
  const [session, setSession] = useState(null);
  const signedInRef = useRef(false);
  signedInRef.current = !!user;

  const refresh = useCallback(async () => {
    try {
      const r = await authApi.me();
      setUser(r.user);
      setSession(r.session ?? null);
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  /** After a sign-in: forget why the last session ended, and learn this one's limits. */
  const started = useCallback((u) => {
    setEndReason(null);
    setUser(u);
    authApi
      .me()
      .then((r) => setSession(r.session ?? null))
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);
  // The server says the session is gone (expired, revoked, or idle for an hour): only then is there a reason to give.
  useEffect(
    () =>
      onUnauthorized(() => {
        if (signedInRef.current) setEndReason((r) => r ?? 'expired');
        setUser(null);
      }),
    [],
  );
  // Another tab signed out (the person, or the idle limit): this one follows at once instead of on its next request.
  useEffect(() => {
    const onStorage = (e) => {
      if (e.key !== SIGNED_OUT_KEY || !e.newValue || !signedInRef.current) return;
      const reason = String(e.newValue).split(':')[1];
      setEndReason(reason === 'idle' ? 'idle' : reason === 'user' ? null : 'expired');
      setUser(null);
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, []);
  // The server's BS calendar (lengths an approved correction may have changed, and each month's status) once someone
  // is signed in; the shipped table stays if it cannot be loaded.
  const signedIn = !!user && !user.mustChangePassword && !user.mustSetUpTwoFactor;
  useEffect(() => {
    if (!signedIn) return;
    shiftsApi
      .bsCalendar()
      .then((c) => setBsCalendar(c))
      .catch(() => undefined);
  }, [signedIn]);
  useEffect(() => onPasswordChangeRequired(() => setUser((u) => (u ? { ...u, mustChangePassword: true } : u))), []);
  useEffect(() => onTwoFactorSetupRequired(() => setUser((u) => (u ? { ...u, mustSetUpTwoFactor: true } : u))), []);
  useEffect(() => onOnboardingRequired(() => setUser((u) => (u ? { ...u, mustCompleteOnboarding: true } : u))), []);

  const value = useMemo(
    () => ({
      user,
      loading,
      refresh,
      login: async (email, password) => {
        const r = await security.login(email, password);
        if ('twoFactorRequired' in r) return r;
        started(r.user);
        return r.user;
      },
      loginWithCode: async (companyCode, employeeCode, secret) => {
        const r = await security.loginCode({ ...(companyCode ? { companyCode } : {}), employeeCode, secret });
        if ('twoFactorRequired' in r) return r;
        started(r.user);
        return r.user;
      },
      completeTwoFactor: async (challenge, code) => {
        const r = await security.loginTwoFactor(challenge, code);
        started(r.user);
        return { user: r.user, usedRecoveryCode: !!r.usedRecoveryCode };
      },
      logout: async () => {
        try {
          await authApi.logout();
        } finally {
          setEndReason(null);
          setUser(null);
          announceSignOut('user');
        }
      },
      // The idle limit passed with nobody at the keyboard (components/SessionTimeout): end the session here too.
      endIdleSession: async () => {
        setEndReason('idle');
        try {
          await authApi.logout();
        } catch {
          /* the server may have ended it already */
        } finally {
          setUser(null);
          announceSignOut('idle');
        }
      },
      hasRole: (...roles) =>
        !!user && (user.roles.includes('owner') || user.roles.includes('admin') || roles.some((r) => user.roles.includes(r))),
      endReason,
      session,
    }),
    [user, loading, refresh, started, endReason, session],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useAuth = () => useContext(Ctx);
