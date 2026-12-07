# Imagem leve da API do RUmo (~25s de build): herda PyTorch, BAAI/bge-m3,
# LiquidAI/d1-omni-600M e dados/chroma_bge-m3 da imagem-base (Dockerfile.base).
ARG BASE_IMAGE=ghcr.io/maykonjuso/residencia-grupo-4-base:latest
FROM ${BASE_IMAGE}

ENV TZ=BRT3

USER user
WORKDIR /app
COPY --chown=user:user rag/ /app/rag/
WORKDIR /app/rag

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8000\")}/saude', timeout=5)"

CMD ["sh", "-c", "uvicorn rumo_rag.api:app --host 0.0.0.0 --port ${PORT:-8000} --limit-concurrency ${RUMO_LIMIT_CONCURRENCY:-32} --timeout-keep-alive 15 --no-access-log"]
