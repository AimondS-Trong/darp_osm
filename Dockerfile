FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY code ./code
COPY tests ./tests
RUN mkdir -p /app/data/geo /app/data/generated /app/data/results

CMD ["python", "-m", "pytest", "tests/test_pipeline.py", "-v"]
