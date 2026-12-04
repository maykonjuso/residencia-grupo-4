# Instruções para execução e implantação

Este guia concentra os passos reproduzíveis para rodar a aplicação **RUmo** localmente (nos modos leve e completo), executar a suíte automatizada de testes e implantar o back-end na nuvem (**Render** e **Vercel**).

---

## 1. Pré-requisitos

| Modo de execução | Requisitos mínimos | Dependências |
|---|---|---|
| **Leve (API + Interface web + Testes)** | Python `3.12`, sem GPU, `< 512 MB` RAM | `requirements-api.txt` (+ `requirements-dev.txt` para testes) |
| **Completo (RAG híbrido + LLM local)** | Python `3.11+`, GPU NVIDIA `8 GB+` (ou `Ollama` local), `~12 GB` em disco | `requirements.txt` (`torch`, `transformers`, `chromadb`, `sentence-transformers`) |
| **Documentação (GitPage)** | Python `3.12` | `requirements-docs.txt` (`mkdocs-material`) |

<p class="legenda">Tabela 1. Perfis de ambiente suportados pelo RUmo.</p>

---

## 2. Execução local — Modo leve (sem GPU)

Ideal para desenvolvimento da interface, demonstrações locais rápidas e validação da API com busca `BM25` + ferramentas determinísticas:

```bash
# 1. Clonar e preparar o ambiente virtual
git clone https://github.com/maykonjuso/residencia-grupo-4.git
cd residencia-grupo-4
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-api.txt

# 2. Subir a API HTTP e os arquivos web estáticos (/web)
cd rag
RUMO_BUSCA=bm25 RUMO_LLM_BACKEND=extrativo RUMO_USAR_D1=0 \
  uvicorn rumo_rag.api:app --host 127.0.0.1 --port 8002
```

Com o servidor ativo:

- **Diagnóstico de saúde:** `http://127.0.0.1:8002/saude`
- **Documentação OpenAPI interativa:** `http://127.0.0.1:8002/docs`
- **Interface web atual (protótipo de perfil + Minha Semana):** `http://127.0.0.1:8002/web/demo-perfil.html` *(atualizar URL caso a interface unificada da Entrega 6 adote outra rota)*

Para ativar redação generativa via **OpenRouter** mantendo o ambiente leve (sem GPU local), defina as variáveis abaixo antes de iniciar o `uvicorn`:

```bash
export RUMO_LLM_BACKEND=openai
export RUMO_OPENAI_URL=https://openrouter.ai/api/v1
export RUMO_OPENAI_MODEL="nvidia/nemotron-3.5-lightning:free"
export RUMO_OPENAI_KEY="<sua-chave-openrouter>"
```

*(Mesmo com `RUMO_LLM_BACKEND=openai`, consultas com dados pessoais do perfil/comprovante permanecem bloqueadas contra envio a LLM externo conforme `#60`.)*

---

## 3. Execução local — Modo completo (ChromaDB + LLM local)

Para executar a busca híbrida (`BAAI/bge-m3` + `BM25` + `RRF`) com geração 100% local (`Qwen2.5-7B-Instruct` via `hf` ou `ollama`):

```bash
pip install -r requirements.txt
cd rag
python -m rumo_rag ingerir            # gera/atualiza chunks.jsonl e o índice ChromaDB
RUMO_BUSCA=hibrido RUMO_LLM_BACKEND=ollama uvicorn rumo_rag.api:app --port 8002
```

Detalhes adicionais de flags de linha de comando e histórico de cardápios estão em [Como executar (Entrega 2)](../entrega-2/como-executar.md).

---

## 4. Testes automatizados e validação da documentação

### 4.1. Suíte de testes (`pytest` + testes do navegador)

```bash
pip install -r requirements-api.txt -r requirements-dev.txt
cd rag
RUMO_CARDAPIO_AUTO_FETCH=0 pytest -q
```

- Funciona **sem rede e sem GPU** (`376+` testes cobrindo `RN-01`–`RN-05`, agentes, validador, privacidade `#60`, Minha Semana `#59`, calendário `#57`, turmas `#56`, alergênicos `#55` e contrato da API).
- Quando `node` está disponível no ambiente, `test_perfil_api.py` também executa `node --test web/rumo-perfil.test.mjs`.

### 4.2. Build estrito da GitPage

```bash
pip install -r requirements-docs.txt
mkdocs build --strict
```

---

## 5. Implantação em nuvem (Deploy)

A arquitetura recomendada de produção na Entrega 6 separa o **back-end completo em Hugging Face Spaces (Docker · 16 GB RAM CPU)** — permitindo rodar a **busca híbrida completa (`ChromaDB` + `BAAI/bge-m3` + `BM25`)** e o classificador real **`LiquidAI/d1-omni-600M`** — do **front-end React + Vite hospedado na Vercel**.

### 5.1. Hugging Face Spaces (Docker · Back-end completo recomendado)

O repositório inclui [`Dockerfile`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/Dockerfile), [`.dockerignore`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/.dockerignore) e [`requirements-hf-space.txt`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/requirements-hf-space.txt) calibrados para o plano gratuito do Hugging Face Spaces (**2 vCPU, 16 GB RAM, 50 GB disco, SDK Docker**):

- **Porta e usuário:** `EXPOSE 7860` executando como UID `1000` (não-root, exigência do HF Spaces) com escrita liberada em `rag/dados/` para a sincronização periódica de `cardapio_semanal.json`.
- **Dependências CPU-only:** instala `torch` e `torchvision` do índice CPU da PyTorch + `libsndfile1` (necessário para `soundfile` do `LiquidAI/d1-omni-600M`), `chromadb`, `sentence-transformers`, `pdfplumber` e `pillow`.
- **Pré-indexação no build:** `ARG PREINDEXAR_CHROMA=1` gera `rag/dados/chroma_bge-m3` automaticamente no build da imagem (use `--build-arg PREINDEXAR_CHROMA=0` para modo somente `BM25`); `RUMO_PREAQUECER_D1=1` pré-carrega o `d1-omni-600M` em segundo plano no `lifespan` sem atrasar o *health check*.
- **Variables e Secrets recomendados no Space:**
  - `RUMO_BUSCA=hibrido`, `RUMO_USAR_D1=1`, `RUMO_PREAQUECER_D1=1`, `RUMO_CARDAPIO_AUTO_FETCH=1`
  - `RUMO_LLM_BACKEND=openai`, `RUMO_OPENAI_URL=https://openrouter.ai/api/v1`, `RUMO_OPENAI_MODEL=nvidia/nemotron-3.5-lightning:free`, `RUMO_OPENAI_TIMEOUT=25`
  - `RUMO_CORS_ORIGINS=https://<seu-front>.vercel.app`
  - **Secrets:** `RUMO_OPENAI_KEY` (e opcionalmente `RUMO_API_TOKEN`)

### 5.2. Vercel (Front-end React + Vite e fallback leve da API)

- **Uso principal na Entrega 6:** hospedar a interface web *mobile-first* apontando `VITE_API_URL` para a URL pública do Space (`https://<usuario>-<space>.hf.space`).
- **Fallback serverless leve da API (sem `d1-omni` nem `ChromaDB`):** o manifesto [`rag/vercel.json`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/rag/vercel.json) + `rag/requirements.txt` continua disponível para deploy leve somente `BM25` (`RUMO_BUSCA=bm25`, `RUMO_USAR_D1=0`, `RUMO_CARDAPIO_AUTO_FETCH=0`), respeitando o limite de 250 MB da Vercel.

### 5.3. Render (alternativa leve contínua — 512 MB RAM)

O manifesto [`render.yaml`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/render.yaml) na raiz do repositório mantém o perfil leve (`512 MB` RAM, `RUMO_BUSCA=bm25`, `RUMO_USAR_D1=0`, `healthCheckPath: /saude`) com sincronização contínua do cardápio.

### 5.4. GitPage (GitHub Pages)

Publicada automaticamente pelo workflow [`.github/workflows/pages.yml`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/.github/workflows/pages.yml) a cada push na branch `main`, executando `mkdocs build --strict`.

---

## 6. Ambiente implantado e checklist pós-deploy (Template)

!!! warning "Seção em desenvolvimento — Template a preencher"
    Preencher esta tabela com as URLs ativas e os resultados do smoke test assim que a interface unificada e o deploy final da Entrega 6 estiverem publicados.

| Item de implantação | Valor / Evidência |
|---|---|
| **URL pública da aplicação (Interface)** | `[A preencher]` |
| **URL pública da API (`/saude`)** | `[A preencher]` |
| **Provedor utilizado** | `[A preencher: ex. Render / Vercel / GitHub Pages]` |
| **Data e commit do deploy validado** | `[A preencher]` |
| **Smoke test `GET /saude`** | `[A preencher: HTTP 200, status ok, chunks = ...]` |
| **Smoke test `POST /perguntar`** | `[A preencher: resposta com [n] e valores_sem_fonte = []]` |
| **Smoke test `POST /minha-semana` + upload LGPD** | `[A preencher: 4 campos extraídos em memória, dia sem aula explícito]` |

<p class="legenda">Tabela 2. Template de verificação do ambiente implantado na Entrega 6.</p>

---

??? abstract "Histórico de revisão"

    | Data | Versão | Descrição | Autor |
    | :---: | :---: | --- | --- |
    | 02/12/2026 | 1.0 | Guia de execução local, testes automatizados, deploy no Render/Vercel e template de validação pós-deploy da Entrega 6 | Grupo 04 |
    | 04/12/2026 | 1.1 | Arquitetura de deploy final: Hugging Face Spaces Docker (16 GB RAM, busca híbrida + `LiquidAI/d1-omni-600M`) para o back-end e Vercel para o front-end (PR #127) | Grupo 04 |
