FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

ARG EMBEDDING_REV=2c4055b12046f11709e9df2c122e59ffbdc2f900
RUN set -eu; mkdir -p /opt/encoder; cd /opt/encoder; \
    for f in tokenizer.json onnx/model_quantized.onnx; do \
      curl -fsSL --retry 3 -o "${f##*/}" "https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2/resolve/$EMBEDDING_REV/$f"; \
    done; \
    echo "66fc00f5f29afcaff34092e1bdd20008ca3918265a82fb9695a551e510cc4ebc  model_quantized.onnx" | sha256sum -c -; \
    echo "b60b6b43406a48bf3638526314f3d232d97058bc93472ff2de930d43686fa441  tokenizer.json" | sha256sum -c -
ENV MD_ENCODER_DIR=/opt/encoder TOKENIZERS_PARALLELISM=false
COPY . .

CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
