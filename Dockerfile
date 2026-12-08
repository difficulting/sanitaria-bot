FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DB_PATH=/data/agenda.db

WORKDIR /srv
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app

# La base de datos queda en el volumen /data (sobrevive a reinicios y actualizaciones).
RUN useradd -m bot && mkdir -p /data && chown bot /data
VOLUME ["/data"]
EXPOSE 8080
USER bot

CMD ["python", "-m", "app.bot"]
