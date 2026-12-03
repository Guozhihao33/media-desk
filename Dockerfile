FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MEDIA_DESK_STORAGE=/var/lib/media-desk PORT=10000
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-noto-cjk && rm -rf /var/lib/apt/lists/*
RUN groupadd --gid 10001 desk && useradd --uid 10001 --gid desk --no-create-home desk \
    && mkdir -p /var/lib/media-desk && chown desk:desk /var/lib/media-desk
COPY requirements.txt requirements-core.txt requirements-media.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=desk:desk app.py server.py media_engine.py cloud_runtime.py wsgi.py gunicorn.conf.py entrypoint.py ./
COPY --chown=desk:desk static ./static
COPY --chown=desk:desk tools ./tools
COPY LICENSE THIRD_PARTY_NOTICES.md ./
EXPOSE 10000
CMD ["python", "entrypoint.py"]
