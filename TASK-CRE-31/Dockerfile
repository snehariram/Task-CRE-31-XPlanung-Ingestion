FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

# shapely / pyproj / psycopg wheels bundle GEOS, PROJ and libpq - no apt packages needed
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src
COPY sql ./sql
COPY tests ./tests

RUN useradd --create-home appuser && mkdir -p /app/out && chown appuser /app/out
USER appuser

ENTRYPOINT ["python", "-m", "bplan_ingest"]
CMD ["--help"]
