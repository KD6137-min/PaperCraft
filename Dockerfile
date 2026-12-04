ARG PYTHON_BASE=python:3.11-slim-bookworm
FROM ${PYTHON_BASE}

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    QT_QPA_PLATFORM=offscreen \
    XDG_CACHE_HOME=/tmp/jypaper-cache

RUN apt-get update && apt-get install -y --no-install-recommends \
    libegl1 libgl1 libopengl0 libfontconfig1 libglib2.0-0 libdbus-1-3 \
    libxkbcommon0 libx11-xcb1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/jypaper
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --system --uid 10001 --home /opt/jypaper jypaper
COPY app ./app
COPY web ./web
USER jypaper
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=3)"
CMD ["python", "-m", "web.server", "--host", "0.0.0.0", "--port", "8080", "--workers", "2"]
