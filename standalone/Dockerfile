FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ENVIRONMENT=production
WORKDIR /srv/yosin-ar
COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY config ./config
COPY scripts ./scripts
EXPOSE 10000
CMD ["sh", "-c", "if [ \"${ENVIRONMENT:-production}\" = \"preview\" ]; then python scripts/prepare_preview_database.py; fi; exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000}"]
