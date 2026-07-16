FROM python:3.10-slim-bookworm

ARG EKA_SERVICE_VERSION=container
ARG EKA_SOURCE_RESTORE_NONCE=local

LABEL org.opencontainers.image.title="NASA Policy Assistant API" \
      org.opencontainers.image.description="Single-container NASA RAG portfolio prototype" \
      org.opencontainers.image.revision="${EKA_SERVICE_VERSION}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    EKA_HOST=0.0.0.0 \
    EKA_INDEX_ROOT=/app/var/index/nasa \
    EKA_INDEX_VARIANT=heading \
    EKA_ENABLE_HOSTED_GENERATION=false \
    EKA_SERVICE_VERSION=${EKA_SERVICE_VERSION}

WORKDIR /app

RUN groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid appuser --create-home --shell /usr/sbin/nologin appuser

COPY requirements-lock.txt ./requirements-lock.txt
RUN python -m pip install --no-cache-dir -r requirements-lock.txt \
    && python -m pip check

# Copy only the service, evaluation driver, and immutable NASA snapshot metadata.
# The source bytes and versioned heading index are recreated below rather than
# inherited from an untracked developer workspace.
COPY --chown=appuser:appuser eka ./eka
COPY --chown=appuser:appuser scripts ./scripts
COPY --chown=appuser:appuser sources ./sources
COPY --chown=appuser:appuser eval ./eval
RUN mkdir -p ./results
COPY --chown=appuser:appuser results/nasa_development_improved.json \
    ./results/nasa_development_improved.json

# The nonce is set to the commit SHA in CI/deployment so a cached layer cannot
# skip restoration and hash verification of the locked NASA source snapshot.
RUN test -n "${EKA_SOURCE_RESTORE_NONCE}" \
    && python scripts/sync_sources.py \
    && python scripts/sync_and_index.py --variant heading --force-rebuild \
    && chown -R appuser:appuser /app

USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; port=os.getenv('EKA_PORT') or os.getenv('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=5).read()"]

CMD ["python", "-m", "eka.api"]
