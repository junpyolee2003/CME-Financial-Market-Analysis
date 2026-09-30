# 24시간 운영용 이미지 (VPS). 비밀값은 이미지에 넣지 않고 docker compose의 env_file로 주입한다.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY src/ src/
COPY config/ config/

# 컨테이너 안에서는 root가 아닌 사용자로 실행한다. data/ 는 볼륨으로 마운트된다.
RUN useradd --create-home --uid 10001 app && mkdir -p /app/data && chown app:app /app/data
USER app

CMD ["python", "-m", "src.main"]
