FROM alpine/helm:3.19.0 AS helm
FROM python:3.12-slim-bookworm
COPY --from=helm /usr/bin/helm /usr/local/bin/helm
WORKDIR /app
COPY code/catalogue/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY code/catalogue/*.py .
COPY code/catalogue/services ./services
COPY code/catalogue/catalogue.json .
COPY code/charts/workstation /app/chart
USER 65532:65532
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["sh", "-ec", "rm -f /metrics/*.db; exec gunicorn --bind=0.0.0.0:8080 --workers=2 --threads=4 --timeout=1200 --log-level=info app:app"]
