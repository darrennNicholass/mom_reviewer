FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    APP_ENV=production \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    EMBEDDING_MODEL_DIR=/opt/mom-model \
    REFERENCE_BUNDLE_PATH=/app/data/reference/reference.zip \
    TOKENIZERS_PARALLELISM=false
WORKDIR /app

COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/app/ backend/app/
COPY scripts/prepare_model.py scripts/prepare_model.py
# Only PUBLIC, checksum-pinned model weights enter the image. Private
# references are downloaded after startup using server-side secrets.
RUN python scripts/prepare_model.py --output /opt/mom-model

COPY frontend/ frontend/
COPY start.sh start.sh
RUN sed -i 's/\r$//' start.sh && chmod +x start.sh \
    && useradd --create-home --uid 10001 reviewer \
    && mkdir -p /app/data/reference && chown -R reviewer:reviewer /app/data
USER reviewer
EXPOSE 8000
CMD ["./start.sh"]
