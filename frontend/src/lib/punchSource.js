/**
 * Which channel a clock-in goes through (AD-6). The installed app, or a phone or tablet in a browser, is 'mobile';
 * a desktop browser is 'web'. The server cannot prove the claim; registered devices stay the strong control.
 * `env` is the browser's window (injected for tests).
 */
export function punchSource(env = typeof window === 'undefined' ? null : window) {
  if (!env) return 'web';
  const media = (q) => {
    try {
      return !!env.matchMedia?.(q).matches;
    } catch {
      return false;
    }
  };
  if (media('(display-mode: standalone)') || media('(display-mode: fullscreen)') || env.navigator?.standalone === true) return 'mobile';
  const nav = env.navigator ?? {};
  const uaMobile = nav.userAgentData?.mobile;
  if (typeof uaMobile === 'boolean') return uaMobile ? 'mobile' : 'web';
  if (/Android|iPhone|iPad|iPod|Mobile/i.test(nav.userAgent ?? '')) return 'mobile';
  // An iPad in desktop mode reports as a Mac with touch.
  if (/Macintosh/.test(nav.userAgent ?? '') && (nav.maxTouchPoints ?? 0) > 1) return 'mobile';
  return 'web';
}
