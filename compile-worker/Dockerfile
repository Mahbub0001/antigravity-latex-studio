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

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Pre-warm Tectonic package cache so first cloud compile stays fast on Koyeb Free
RUN printf '\\documentclass{article}\\usepackage{amsmath,amssymb,graphicx}\\begin{document}warmup $x^2$\\end{document}\n' > /tmp/warm.tex \
    && tectonic /tmp/warm.tex --outdir /tmp \
    && rm -f /tmp/warm.*

COPY compile_server.py .

EXPOSE 8000
CMD ["sh", "-c", "uvicorn compile_server:app --host 0.0.0.0 --port ${PORT:-8000}"]
