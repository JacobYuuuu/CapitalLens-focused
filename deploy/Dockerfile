# CapitalLens public demo: the API and the web app in one container, so the whole app runs as a
# single free web service (one URL, one cold start). Safe to expose publicly: PUBLIC_DEMO forces
# the fictional demonstration data, gives each visitor a private sandbox and turns off the LLM,
# and no API keys are needed or used. For a full private deployment use docker-compose.yml.
#
# Build from the repository root:  docker build -f deploy/Dockerfile -t capitallens-demo .

FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# Next.js fixes the /api proxy target at build time; the API listens inside the same container.
ENV API_URL=http://127.0.0.1:8000 NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 MPLCONFIGDIR=/tmp/matplotlib \
    NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 \
    PUBLIC_DEMO=true SESSION_COOKIE_SECURE=true LIVE_DATA_ENABLED=false \
    DATABASE_URL=sqlite:////app/data/capitallens.db PORT=3000
# Free plans give a fraction of one CPU but report the host's core count; one maths thread
# avoids OpenBLAS threads fighting over that slice (measured: about 2x faster).
ENV OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
WORKDIR /app
COPY backend/requirements.txt api/requirements.txt
RUN pip install -r api/requirements.txt
COPY backend/app api/app
RUN python -c "import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt; plt.figure()"
COPY --from=web /usr/local/bin/node /usr/local/bin/node
COPY --from=web /web/.next/standalone web/
COPY --from=web /web/.next/static web/.next/static
COPY deploy/start.sh start.sh
RUN useradd --create-home --uid 10001 capitallens && mkdir -p data && chown capitallens data \
    && chmod 755 start.sh
USER capitallens
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://localhost:{os.environ[\"PORT\"]}/api/health')"
CMD ["./start.sh"]
