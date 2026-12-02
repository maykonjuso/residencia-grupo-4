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

### 5.1. Render (recomendado para API contínua com sincronização do cardápio)

O manifesto [`render.yaml`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/render.yaml) na raiz do repositório já configura o serviço web `rumo-api` no plano gratuito (`512 MB` RAM):

- **Build command:** `pip install -r requirements-api.txt`
- **Start command:** `cd rag && uvicorn rumo_rag.api:app --host 0.0.0.0 --port $PORT --no-access-log`
- **Health check:** `/saude`
- **Variáveis de ambiente principais:** `PYTHON_VERSION=3.12.8`, `RUMO_BUSCA=bm25`, `RUMO_LLM_BACKEND=openai`, `RUMO_OPENAI_URL=https://openrouter.ai/api/v1`, `RUMO_OPENAI_MODEL`, `RUMO_OPENAI_TIMEOUT=25`, `RUMO_USAR_D1=0`, além dos segredos configurados apenas no painel (`RUMO_OPENAI_KEY` e `RUMO_API_TOKEN`).
- Por rodar em processo contínuo, o loop periódico de sincronização de `cardapio_semanal.json` permanece ativo (a cada `3600 s`).

### 5.2. Vercel (deploy serverless leve)

O manifesto [`rag/vercel.json`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/rag/vercel.json) + `rag/requirements.txt` configura o deploy serverless apontando para `/api/index.py`:

- **Root Directory:** `rag`
- **Timeout da função:** `60 s` (`maxDuration: 60`)
- **Exclusões de bundle:** `testes/**`, `avaliacao/**`, `dados/texto/**`, `dados/curados/**`, `dados/originais/**`, `dados/brutos/**`, `dados/chroma*/**`.
- **Observação operacional:** quando `VERCEL` está definido no ambiente, o agendador em segundo plano do cardápio é desativado automaticamente em `api.py` por se tratar de ambiente serverless com disco efêmero.

### 5.3. GitPage (GitHub Pages)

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
