# Back-end completo do RUmo para Hugging Face Spaces (SDK: Docker · 2 vCPU / 16 GB RAM).
# Roda FastAPI (porta 7860) + busca híbrida (ChromaDB + BAAI/bge-m3 + BM25) +
# classificador LiquidAI/d1-omni-600M + sincronização automática do cardápio do RU Gama.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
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

# HF Spaces executa o contêiner como UID 1000 (não-root)
RUN useradd -m -u 1000 user
WORKDIR /app

COPY requirements-hf-space.txt ./
RUN pip install --no-cache-dir -r requirements-hf-space.txt

COPY --chown=user:user rag/ /app/rag/
RUN mkdir -p /home/user/.cache/huggingface /app/rag/dados/cardapios \
    && chown -R user:user /home/user/.cache /app/rag/dados

USER user
WORKDIR /app/rag

# Pré-indexa ChromaDB (BAAI/bge-m3) no build caso dados/chroma_bge-m3 ainda não esteja presente.
# Defina --build-arg PREINDEXAR_CHROMA=0 para build rápido em modo BM25.
ARG PREINDEXAR_CHROMA=1
RUN if [ "$PREINDEXAR_CHROMA" = "1" ] && [ ! -d "dados/chroma_bge-m3" ]; then \
        python indexar_chunks.py; \
    fi

# Opcional: pré-baixa os pesos do LiquidAI/d1-omni-600M na imagem (--build-arg PREBAIXAR_D1=1)
ARG PREBAIXAR_D1=0
RUN if [ "$PREBAIXAR_D1" = "1" ]; then \
        python -c "from rumo_rag import reescrita; reescrita._carregar_decisor()"; \
    fi

EXPOSE 7860

CMD ["uvicorn", "rumo_rag.api:app", "--host", "0.0.0.0", "--port", "7860", "--no-access-log"]
