# Abstract AWS Launchpad — hosted, export-only container.
#
# Build stage produces the SAME .pyz the Light package ships, so the container and
# the download are byte-identical artifacts rather than two things that drift.
#
# This image deliberately contains NO aws CLI, NO terraform and NO cfn-lint. That is
# the third of three independent layers making "it cannot touch an AWS account" true:
#   1. the image has no binary to invoke,
#   2. the task/instance role carries no AWS credentials,
#   3. LAUNCHPAD_EXPORT_ONLY=1 makes the server refuse those routes outright.
# Any one of them can be undone by a config change; all three at once is a decision.

FROM python:3.12-slim AS build
WORKDIR /src
COPY . .
RUN python3 make_portable.py && test -f dist/abstract-launchpad.pyz

FROM python:3.12-slim
LABEL org.opencontainers.image.title="Abstract AWS Launchpad" \
      org.opencontainers.image.vendor="Abstract Security" \
      org.opencontainers.image.description="Export-only AWS onboarding cockpit (Light flow)"

# Unprivileged. A REAL shell, not nologin: devcontainers run postAttachCommand through
# the user's login shell, and nologin presents as "the app just never started" with no
# error anywhere. Nothing is exposed by it — there is no SSH and no shell entrypoint.
RUN useradd --system --create-home --shell /bin/bash launchpad
WORKDIR /app
COPY --from=build /src/dist/abstract-launchpad.pyz /app/abstract-launchpad.pyz
USER launchpad

# Container defaults. Each one is inert on a desktop run — the app's own defaults are
# unchanged — and every deviation is announced in the startup banner.
ENV LAUNCHPAD_BIND=0.0.0.0 \
    LAUNCHPAD_PORT=8321 \
    LAUNCHPAD_LIGHT=1 \
    LAUNCHPAD_EXPORT_ONLY=1 \
    LAUNCHPAD_NO_OPEN=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# No LAUNCHPAD_ACCESS_CODE here on purpose: a code baked into an image is a published
# code. Supply it at run time. Without it the server refuses to start on 0.0.0.0.
EXPOSE 8321

# Hits the real HTTP path. Answers 200 as the login page when the gate is on and as
# the app when it is off, so it proves the listener in both configurations.
HEALTHCHECK --interval=30s --timeout=4s --start-period=5s --retries=3 \
  CMD python3 -c "import urllib.request,os,sys; \
sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('LAUNCHPAD_PORT','8321')+'/',timeout=3).status==200 else 1)"

CMD ["python3", "/app/abstract-launchpad.pyz"]
