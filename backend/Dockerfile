FROM python:3.12-slim

WORKDIR /app

# Optional system binaries for OCR & video audio extraction (uncomment if needed):
# RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg tesseract-ocr && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini .
COPY alembic ./alembic
COPY scripts ./scripts
COPY app ./app

ENV ENVIRONMENT=production
ENV PORT=8000

EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
