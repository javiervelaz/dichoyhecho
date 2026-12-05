FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg poppler-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
# Dependencias fijadas con hashes, solo wheels
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes --only-binary :all: --no-deps -r requirements.txt
COPY app ./app

RUN useradd --create-home worker && mkdir -p /data && chown worker /data
USER worker

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
