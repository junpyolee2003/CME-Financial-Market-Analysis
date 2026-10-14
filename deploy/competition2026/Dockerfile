FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
WORKDIR /app
COPY requirements-api.txt requirements-mnq.txt ./
RUN python -m pip install --no-cache-dir -r requirements-mnq.txt
COPY services/__init__.py ./services/__init__.py
COPY services/trading ./services/trading
COPY docs/competition2026 ./docs/competition2026
RUN useradd --uid 10001 --create-home trader && mkdir -p /state && chown trader:trader /state
USER trader
ENTRYPOINT ["python", "-m", "services.trading.runner"]
CMD ["--dataset", "/input/dataset.json", "--state-dir", "/state", "--watch"]
