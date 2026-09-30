FROM python:3.12-slim
WORKDIR /app
COPY ingestion/requirements.txt ingestion/requirements.txt
RUN pip install --no-cache-dir -r ingestion/requirements.txt && useradd -m -u 10001 telegram && mkdir /session && chown telegram:telegram /session
COPY ingestion ingestion
USER telegram
ENV TELEGRAM_SESSION=/session/account.session
CMD ["python", "-m", "ingestion", "run"]
