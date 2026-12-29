FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    PDF_CACHE_DIR=/tmp/pdf_cache \
    PDF_CACHE_MAX_MB=150

RUN apt-get update && apt-get install -y --no-install-recommends \
      curl ca-certificates fontconfig fonts-noto-core \
      libgraphite2-3 libharfbuzz0b libfreetype6 libfontconfig1 libstdc++6 \
    && rm -rf /var/lib/apt/lists/* \
    && fc-cache -f

# Install Tectonic XeTeX binary
RUN curl --proto '=https' --tlsv1.2 -fsSL https://drop-sh.fullyjustified.net | sh \
    && mv tectonic /usr/local/bin/tectonic \
    && chmod +x /usr/local/bin/tectonic

RUN useradd -m -u 10001 worker && mkdir -p /tmp/pdf_cache && chown -R worker:worker /tmp/pdf_cache

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY compile_server.py .
RUN chown -R worker:worker /app

USER worker

# Pre-warm Tectonic package cache as the runtime user so cache is immediately readable
RUN printf '\\documentclass{article}\\usepackage{amsmath,amssymb,graphicx}\\begin{document}warmup $x^2$\\end{document}\n' > /tmp/warm.tex \
    && tectonic /tmp/warm.tex --outdir /tmp \
    && rm -f /tmp/warm.*

EXPOSE 8000
CMD ["sh", "-c", "uvicorn compile_server:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --limit-concurrency 6"]
