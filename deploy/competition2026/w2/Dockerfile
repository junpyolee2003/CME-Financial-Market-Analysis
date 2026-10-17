# Prepared only. Image digest and host entitlement must be reviewed at deployment.
FROM python:3.11.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
WORKDIR /app
COPY requirements-api.txt requirements-mnq.txt ./
RUN pip install --no-cache-dir -r requirements-mnq.txt && useradd --uid 10001 --create-home worker
COPY services ./services
USER 10001:10001
ENTRYPOINT ["python", "-m", "services.trading.bplus.w2"]
