/**
 * The screens a signed-in person must get through before the app, in order: a forced password change, two-step sign-in
 * set up when the company requires it, then self-onboarding when HR asked for it. HR and administrators are never held
 * by onboarding (the server lets them work too): they see a banner and open /onboarding themselves.
 */

/** HR, an administrator or support: the roles that keep working while their own onboarding is pending. */
export const worksDuringOnboarding = (user) => !!user && ['owner', 'admin', 'hr'].some((r) => (user.roles ?? []).includes(r));

/** The path the person must be on, or null when nothing holds them. */
export function gateFor(user) {
  if (!user) return null;
  if (user.mustChangePassword) return '/change-password';
  if (user.mustSetUpTwoFactor) return '/setup-two-step';
  if (user.mustCompleteOnboarding && !worksDuringOnboarding(user)) return '/onboarding';
  return null;
}

/** Show the "finish your onboarding" banner (HR whose own onboarding is pending). */
export const onboardingBanner = (user) => !!user?.mustCompleteOnboarding && worksDuringOnboarding(user);
