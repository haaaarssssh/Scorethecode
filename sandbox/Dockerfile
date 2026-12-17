# Sandbox image: bare Python 3.11 + the runner, running as an unprivileged user.
# Build from the project root: docker build -f sandbox/Dockerfile -t scorethecode-sandbox .
FROM python:3.11-slim
# No .pyc writes: the container filesystem is read-only at run time.
ENV PYTHONDONTWRITEBYTECODE=1
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin sandbox
COPY app/runner.py /app/runner.py
USER sandbox
WORKDIR /tmp
# -I: isolated mode, ignore PYTHON* env vars and user site dirs.
ENTRYPOINT ["python", "-I", "/app/runner.py"]
