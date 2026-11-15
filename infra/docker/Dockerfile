# Hajiri in one image; the compose file runs it as web, worker and gateway (or, with the split profile,
# a scheduler and task workers in place of the worker).
# Build context: repository root.
#   docker build -f infra/docker/Dockerfile -t hajiri .
# infra/docker/Dockerfile.dockerignore keeps .env files, virtualenvs, node_modules, data and logs out of the image.
#
# Supply chain (SEC-B-19): base images are pinned by digest (update the tag and the digest together, after review),
# npm packages install from the lockfile without running their install scripts, and Python packages install only
# with the hashes in server/requirements.lock (scripts/lock_requirements.py writes it).

# ---- the web app: React (frontend/) built with Vite into /build/server/frontend_build
FROM node:22-bookworm-slim@sha256:e9f565d32859f0cbfb52125eafe8be39390f24dac302dc3cdf566e8ba3ab21ee AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY frontend/ ./
RUN npx vite build --logLevel warn && test -f /build/server/frontend_build/index.html

# ---- the server: Django, serving the API and the web app's build
FROM python:3.13-slim-bookworm@sha256:a5a7017efc5969e00ae2b91c8eb0631049a569652aa4ffc4501769049ae45c72

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DJANGO_SETTINGS_MODULE=config.settings
WORKDIR /app

COPY server/requirements.txt server/requirements.lock server/
# Everything at the locked version and hash, waitress (which serves the web app and the gateway) included.
RUN pip install --require-hashes --no-deps -r server/requirements.lock

COPY server/ server/
# The web app built in the first stage (the committed server/frontend_build is left out of the context).
COPY --from=frontend /build/server/frontend_build server/frontend_build
COPY scripts/django_ops.py scripts/django_ops.py
# The least-privileged role grants (manage.py provision_db_roles runs them; SEC-B-13).
COPY infra/db/provision-roles.sql infra/db/provision-roles.sql
COPY infra/docker/entrypoint.sh /usr/local/bin/hajiri-entrypoint

# Static files are collected at build time; WhiteNoise serves them from server/staticfiles, and the web app's build
# from server/frontend_build at the site root.
RUN cd server && DATABASE_URL=postgres://build@localhost/build python manage.py collectstatic --noinput >/dev/null \
 && useradd --system --uid 10001 --home-dir /app hajiri \
 && mkdir -p /app/server/data/raw && chown -R hajiri /app/server/data \
 && chmod 755 /usr/local/bin/hajiri-entrypoint
USER hajiri

ENV PORT=3000 RUN_WORKER=false WHITENOISE_USE_FINDERS=false GATEWAY_RAW_DIR=/app/server/data/raw
EXPOSE 3000 8080
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s CMD ["python", "/app/scripts/django_ops.py", "health"]
ENTRYPOINT ["hajiri-entrypoint"]
CMD ["web"]
