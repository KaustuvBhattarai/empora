"""URLs of the web process. Every app mounts its JSON endpoints at the site root with the TS paths (/api/v1/...).
Every other address is the React app (frontend/, built into server/frontend_build/): empora.web.views.spa answers
its index.html and React Router shows the page, as the TS API served apps/web/dist. WhiteNoise serves the build's
files (/assets/*, sw.js, manifest.webmanifest, icons) and /static/ before any of this runs. The device gateway has
its own URLconf (config/gateway_urls.py)."""
from django.urls import include, path, re_path

from empora.web.views import spa

urlpatterns = [
    path('', include('empora.group.urls')),
    path('', include('empora.group_admin.urls')),
    path('', include(('empora.web.urls', 'web'))),
    path('', include(('empora.files.urls', 'files'))),
    path('', include(('empora.notifications.urls', 'notifications'))),
    path('', include(('empora.features.urls', 'features'))),
    path('', include(('empora.company_settings.urls', 'company_settings'))),
    path('', include(('empora.reports.urls', 'reports'))),
    path('', include(('empora.attendance.urls', 'attendance'))),
    path('', include(('empora.worker.urls', 'worker'))),
    path('', include(('empora.integrations.urls', 'integrations'))),
    path('', include(('empora.workflow.urls', 'workflow'))),
    path('', include(('empora.devices.urls', 'devices'))),
    path('', include(('empora.dashboard.urls', 'dashboard'))),
    path('', include(('empora.leave.urls', 'leave'))),
    path('', include(('empora.people.urls', 'people'))),
    path('', include(('empora.employees.urls', 'employees'))),
    path('', include(('empora.imports.urls', 'imports'))),
    path('', include(('empora.lifecycle.urls', 'lifecycle'))),
    path('', include(('empora.shifts.urls', 'shifts'))),
    path('', include(('empora.regularisation.urls', 'regularisation'))),
    path('', include(('empora.documents.urls', 'documents'))),
    path('', include(('empora.esign.urls', 'esign'))),
    path('', include(('empora.hiring.urls', 'hiring'))),
    path('', include(('empora.careers.urls', 'careers'))),
    path('', include(('empora.tasks.urls', 'tasks'))),
    path('', include(('empora.timesheets.urls', 'timesheets'))),
    path('', include(('empora.helpdesk.urls', 'helpdesk'))),
    path('', include(('empora.engage.urls', 'engage'))),
    path('', include(('empora.expenses.urls', 'expenses'))),
    path('', include(('empora.performance.urls', 'performance'))),
    path('', include(('empora.learning.urls', 'learning'))),
    path('', include(('empora.insights.urls', 'insights'))),
    path('', include(('empora.relations.urls', 'relations'))),
    path('', include(('empora.ot.urls', 'ot'))),
    path('', include(('empora.attendance_tools.urls', 'attendance_tools'))),
    path('', include(('empora.punch.urls', 'punch'))),
    path('', include(('empora.field.urls', 'field'))),
    path('', include(('empora.kiosk.urls', 'kiosk'))),
    path('', include(('empora.payroll.urls', 'payroll'))),
    path('', include(('empora.workforce.urls', 'workforce'))),
    path('', include(('empora.contractors.urls', 'contractors'))),
    path('', include(('empora.privacy.urls', 'privacy'))),
    path('', include(('empora.changelog.urls', 'changelog'))),
    # The React app: every address outside /api/ and /static/ (TS: app.get(/^\/(?!api\/|health).*/, index.html)).
    # A clock-in device pointed at the web port by mistake gets a 404, not the app's HTML (its routes live on the
    # gateway process, config/gateway_urls.py).
    re_path(r'^(?!api/|static/|health$|(?i:iclock|hikvision)/).*$', spa, name='spa'),
]

handler400 = 'config.errors.bad_request'
handler403 = 'config.errors.forbidden'
handler404 = 'config.errors.not_found'
handler500 = 'config.errors.server_error'
