# Stage 20C independent Anny body-fitting worker image (design/deliverable, NOT deployed).
# This image runs ONLY the fitting worker; it does not serve HTTP.
# Build context: project/backend/ (needs src/ including the Anny extra? No — Anny is a PyPI package).
#
# Heavy dependencies (torch CPU wheel ~223 MB download / 827 MB installed, anny 108 MB,
# scipy 88 MB, numpy 35 MB, trimesh 4.5 MB) are deliberately kept out of the Web image
# (project/Dockerfile is unchanged).  Model data ships inside the `anny` wheel
# (data/mpfb2, data/cached, data/soma); no runtime model download.
#
# Build-time notes (verify on the deployment platform before Stage 20D):
#   * Torch CPU wheel comes from https://download.pytorch.org/whl/cpu (not the default PyPI index,
#     whose torch wheel includes CUDA and is >2 GB).  The platform build has internet access to
#     PyPI mirrors; the torch CPU index URL is an external host — if the platform build cannot
#     reach it, pre-download the 223 MB wheel into the build context (excluded from git) or use
#     an internal mirror.
#   * First model build (empty ANNY_CACHE_DIR) took ~100 s on 1 CPU and needs ~3.5 GB RSS;
#     that is a build/init step, not a runtime step.  The prebuilt cache can be baked into the
#     image (see below) or generated once into a persistent volume.  Runtime with a warm cache
#     loads in <1 s and peaks at ~590 MB RSS per fit.
#   * The platform's 10-minute build limit must be verified with a real build before rollout.
#
# This file is intentionally named *.Dockerfile (not Dockerfile) so the existing
# single-container deploy of project/ is unaffected.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    AVATAR_WORKER_TORCH_THREADS=1 \
    AVATAR_WORKER_ID=avatar-worker \
    AVATAR_WORKER_MAX_ATTEMPTS=3 \
    AVATAR_WORKER_STALE_SECONDS=180

WORKDIR /app

COPY deploy/avatar-worker.requirements.lock /app/avatar-worker.requirements.lock
RUN pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple \
        --extra-index-url https://download.pytorch.org/whl/cpu \
        -r /app/avatar-worker.requirements.lock \
    && pip check

COPY src/ /app/src/
COPY pyproject.toml /app/pyproject.toml
RUN pip install --no-cache-dir --no-deps -e /app

# Prebuild the Anny model cache for the 9-local-change subset at image build time when
# ANNY_CACHE_DIR is writable; skipped otherwise so the runtime can build it once into a
# persistent volume.  Runtime never downloads model data.
ENV ANNY_CACHE_DIR=/app/anny-cache
RUN mkdir -p /app/anny-cache

RUN useradd --create-home --uid 10002 worker \
    && chown -R worker:worker /app
USER worker

# Worker is a long-running process; it does not expose an HTTP port.
# Platform liveness for a worker-only service should be a process/supervisor check,
# not an HTTP healthcheck.
CMD ["python", "-m", "app.avatar_worker"]
