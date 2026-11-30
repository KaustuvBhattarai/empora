// Inter with its optical-size axis: large titles get the tighter display cut, as San Francisco does on Apple devices.
import '@fontsource-variable/inter/opsz.css';
import '@fontsource-variable/jetbrains-mono';
// Michroma: the face of the Empora name, for the footer of the sign-in screens. Its file is fetched only where it shows.
import '@fontsource/michroma';
// Devanagari for Nepali names: font-display swap and unicode-range subsets, so it never delays the first paint.
import '@fontsource-variable/noto-sans-devanagari/wght.css';
import '@mantine/core/styles.css';
import '@mantine/notifications/styles.css';
import '@mantine/spotlight/styles.css';
import './styles.css';
import { StrictMode, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Notifications } from '@mantine/notifications';
import { createBrowserRouter, RouterProvider, useRouteError } from 'react-router-dom';
import { AppearanceProvider } from './components/AppearanceProvider';
import { CrashPanel, ErrorBoundary } from './components/ErrorBoundary';
import { AuthProvider } from './auth/AuthProvider';
import { reportClientError } from './lib/clientErrors';
import { installDialogFocus } from './lib/dialogFocus';
import { moveLegacyKeys } from './lib/legacyStorage';
import { installListKeys } from './lib/listKeys';
import { App } from './App';

document.documentElement.lang = 'en';
// Keys this browser stored under the app's name before the rename to Empora move to their current names first.
moveLegacyKeys();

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

// A newly opened dialog focuses its first field, not its close button (UX-003).
installDialogFocus();
installListKeys();

/** The router's own error screen: a crash in the frame itself (each page has its own boundary in Layout). */
function RouteCrash() {
  const error = useRouteError();
  const [reference] = useState(() => reportClientError(error, null, 'route'));
  return <CrashPanel full error={error} reference={reference} />;
}

// A data router around the app's routes (App.jsx keeps its <Routes>): it is what lets a form ask before the person
// leaves it with unsaved changes (lib/useUnsavedChanges), and it gives the frame an error screen.
const router = createBrowserRouter([{ path: '*', element: <App />, errorElement: <RouteCrash /> }]);

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <AppearanceProvider>
      <Notifications position="bottom-right" />
      <ErrorBoundary full>
        <AuthProvider>
          <RouterProvider router={router} />
        </AuthProvider>
      </ErrorBoundary>
    </AppearanceProvider>
  </StrictMode>,
);
