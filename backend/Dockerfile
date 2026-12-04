FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AUTO_CREATE_TABLES=false \
    SEED_DEMO_DATA=false \
    PORT=8000

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=90s --start-interval=2s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
# Apply migrations and load demo data into an empty database, then start the API.
CMD ["sh", "-c", "python -m app.prestart && uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
