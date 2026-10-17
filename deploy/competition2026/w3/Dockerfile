# PREPARED ONLY: no build/run/hosting or durable volume attestation claimed.
FROM python:3.12.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
WORKDIR /app
COPY requirements-api.txt requirements-mnq.txt ./
RUN pip install --no-cache-dir -r requirements-mnq.txt && useradd --uid 10001 --create-home worker
COPY services ./services
USER 10001:10001
ENTRYPOINT ["python", "-m", "services.trading.bplus.w3.supervisor"]
