import { describe, expect, it } from 'vitest';
import { gateFor, onboardingBanner } from './gates';

const employee = { roles: ['employee'] };

describe('the screens before the app', () => {
  it('goes password, then two-step sign-in, then onboarding', () => {
    expect(gateFor({ ...employee, mustChangePassword: true, mustSetUpTwoFactor: true, mustCompleteOnboarding: true })).toBe(
      '/change-password',
    );
    expect(gateFor({ ...employee, mustSetUpTwoFactor: true, mustCompleteOnboarding: true })).toBe('/setup-two-step');
    expect(gateFor({ ...employee, mustCompleteOnboarding: true })).toBe('/onboarding');
    expect(gateFor(employee)).toBe(null);
    expect(gateFor(null)).toBe(null);
  });

  it('never holds HR or an administrator: they get a banner instead', () => {
    for (const roles of [['hr'], ['admin'], ['employee', 'hr']]) {
      const u = { roles, mustCompleteOnboarding: true };
      expect(gateFor(u)).toBe(null);
      expect(onboardingBanner(u)).toBe(true);
    }
    expect(onboardingBanner({ ...employee, mustCompleteOnboarding: true })).toBe(false);
    expect(onboardingBanner({ roles: ['hr'] })).toBe(false);
  });
});
