// Inter with its optical-size axis: large titles get the tighter display cut, as San Francisco does on Apple devices.
import '@fontsource-variable/inter/opsz.css';
import '@fontsource-variable/jetbrains-mono';
// Outfit: the display face of the sign-in titles. Its file is fetched only where a title uses it.
import '@fontsource-variable/outfit';
// Devanagari for Nepali names: font-display swap and unicode-range subsets, so it never delays the first paint.
import '@fontsource-variable/noto-sans-devanagari/wght.css';
import '@mantine/core/styles.css';
import '@mantine/notifications/styles.css';
import '@mantine/spotlight/styles.css';
import './styles.css';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { Notifications } from '@mantine/notifications';
import { BrowserRouter } from 'react-router-dom';
import { AppearanceProvider } from './components/AppearanceProvider';
import { AuthProvider } from './auth/AuthProvider';
import { App } from './App';

document.documentElement.lang = 'en';

// Installable app: the service worker caches the app shell only (never API data). Not in development, where it would cache Vite's modules.
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => undefined);
  });
}

// After a new release the old page's lazily loaded files are gone from the server. Load the new release instead of
// showing a blank page; at most once a minute, so a file that is really missing cannot cause a reload loop.
window.addEventListener('vite:preloadError', (event) => {
  let last = 0;
  try {
    last = Number(sessionStorage.getItem('hj-reloaded-at')) || 0;
  } catch {
    /* storage blocked: still reload once */
  }
  if (Date.now() - last < 60000) return;
  try {
    sessionStorage.setItem('hj-reloaded-at', String(Date.now()));
  } catch {
    /* ignore */
  }
  event.preventDefault();
  window.location.reload();
});

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <AppearanceProvider>
      <Notifications position="bottom-right" />
      <AuthProvider>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </AuthProvider>
    </AppearanceProvider>
  </StrictMode>,
);
