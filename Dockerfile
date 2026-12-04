# Back-end completo do RUmo em Docker (alvo principal: Azure Container Apps · Consumption 4 vCPU / 8 GiB).
# Roda FastAPI (porta configurável via $PORT, padrão 8000) + busca híbrida (ChromaDB + BAAI/bge-m3 + BM25) +
# classificador LiquidAI/d1-omni-600M + sincronização automática do cardápio do RU Gama.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    HF_HOME=/home/user/.cache/huggingface \
    SENTENCE_TRANSFORMERS_HOME=/home/user/.cache/huggingface \
    RUMO_BUSCA=hibrido \
    RUMO_EMBEDDING=BAAI/bge-m3 \
    RUMO_USAR_D1=1 \
    RUMO_PREAQUECER_D1=1 \
    RUMO_LLM_BACKEND=openai \
    RUMO_OPENAI_URL=https://openrouter.ai/api/v1 \
    RUMO_OPENAI_MODEL=nvidia/nemotron-3.5-lightning:free \
    RUMO_OPENAI_TIMEOUT=25 \
    RUMO_CARDAPIO_AUTO_FETCH=1

# libsndfile1 é exigida pelo soundfile (usado pelo LiquidAI/d1-omni-600M)
RUN apt-get update \
    && apt-get install -y --no-install-recommends libsndfile1 ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Executa como usuário não-root (UID 1000)
RUN useradd -m -u 1000 user
WORKDIR /app

COPY requirements-docker.txt ./
RUN pip install --no-cache-dir -r requirements-docker.txt

RUN mkdir -p /home/user/.cache/huggingface /app/rag/dados/cardapios \
    && chown -R user:user /home/user/.cache /app/rag

USER user

# Pré-baixa BAAI/bge-m3 e LiquidAI/d1-omni-600M antes de copiar rag/, para reaproveitar
# o cache de camadas do Docker e zerar downloads em cold starts (scale-to-zero na Azure).
# Defina --build-arg PREBAIXAR_MODELOS=0 para builds leves de desenvolvimento.
ARG PREBAIXAR_MODELOS=1
RUN if [ "$PREBAIXAR_MODELOS" = "1" ]; then \
        python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-m3')" \
        && python -c "from transformers import AutoModel; AutoModel.from_pretrained('LiquidAI/d1-omni-600M', trust_remote_code=True)"; \
    fi

COPY --chown=user:user rag/ /app/rag/
WORKDIR /app/rag

# Pré-indexa ChromaDB (BAAI/bge-m3) no build caso dados/chroma_bge-m3 ainda não esteja presente.
# Defina --build-arg PREINDEXAR_CHROMA=0 para build rápido em modo BM25.
ARG PREINDEXAR_CHROMA=1
RUN if [ "$PREINDEXAR_CHROMA" = "1" ] && [ ! -d "dados/chroma_bge-m3" ]; then \
        python indexar_chunks.py; \
    fi

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8000\")}/saude', timeout=5)"

CMD ["sh", "-c", "uvicorn rumo_rag.api:app --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]
