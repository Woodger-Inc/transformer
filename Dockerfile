# syntax=docker/dockerfile:1
FROM registry.fedoraproject.org/fedora:44

WORKDIR /app
RUN dnf -y install ca-certificates python3 python-pip-wheel libgomp libstdc++ shadow-utils \
    && dnf clean all \
    && groupadd --gid 10001 transformer \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin transformer \
    && install -d -m 0700 -o transformer -g transformer /tmp/transformer models recovery telemetry

COPY requirements.txt ./
RUN /usr/bin/python3 -m venv .venv \
    && .venv/bin/python -m pip install --no-cache-dir --only-binary=:all: -r requirements.txt \
    && .venv/bin/python -m pip check

COPY pyproject.toml ./
COPY app/ ./app/
USER 10001:10001

ARG TRANSFORMER_GIT_COMMIT
ENV TRANSFORMER_GIT_COMMIT=${TRANSFORMER_GIT_COMMIT} \
    TRANSFORMER_REQUIRE_STORAGE_MATCH=true \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
RUN .venv/bin/python -c "from app.service.bootstrap.build_identity import load_build_identity; load_build_identity()" \
    && .venv/bin/python app/main.py --version

EXPOSE 8815
# Сохраняем UMask=0077 из systemd и передаём сигналы напрямую процессу Flight.
ENTRYPOINT ["/bin/sh", "-c", "umask 077 && exec /app/.venv/bin/python app/main.py \"$@\"", "transformer"]
CMD ["flight", "serve", "--host=0.0.0.0", "--port=8815"]
