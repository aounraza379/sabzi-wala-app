# Sabzi Wala Backend + Single Background Worker
# Target: Hugging Face Spaces (Docker SDK, Free CPU Basic, port 7860) or Render Free
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=7860 \
    PYTHONPATH=/app \
    WORKER_LOCKFILE_PATH=/tmp/sabziwala_worker.lock

# Non-root UID 1000 user required by Hugging Face Spaces Docker SDK
RUN useradd -m -u 1000 user

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY app /app/app
COPY start.sh /app/start.sh

# Normalize line endings in case built from Windows checkout, and make executable
RUN sed -i 's/\r$//' /app/start.sh && \
    chmod +x /app/start.sh && \
    chown -R user:user /app

USER user

EXPOSE 7860

CMD ["/app/start.sh"]
