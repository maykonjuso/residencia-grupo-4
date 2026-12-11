# Instruções para execução e implantação

Este guia concentra os passos reproduzíveis para rodar a aplicação **RUmo** localmente (nos modos leve e completo), executar a suíte automatizada de testes e implantar o back-end em produção na **VM Azure (`Standard_B2s_v2`, Azure for Students) com Caddy HTTPS e Watchtower**, integrado ao portal **FcteMapping**.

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

Para ativar redação generativa via **Groq** (provedor usado em produção, compatível com a API OpenAI) mantendo o ambiente leve sem GPU local, defina as variáveis abaixo antes de iniciar o `uvicorn`:

```bash
export RUMO_LLM_BACKEND=openai
export RUMO_OPENAI_URL=https://api.groq.com/openai/v1
export RUMO_OPENAI_MODEL="openai/gpt-oss-20b"
export RUMO_OPENAI_KEY="<sua-chave-groq>"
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

- Funciona **sem rede e sem GPU** (`415` testes Python consolidados — `2.958` subtestes — cobrindo `RN-01`–`RN-05`, agentes, validador, privacidade `#60`, Minha Semana `#59`, calendário `#57`, turmas `#56`, alergênicos `#55`, hardening OWASP e contrato da API).
- No CI (`.github/workflows/testes.yml`), o job também executa Node 22 com `node --test rag/web/*.test.mjs`.
- Para validar o ambiente de produção já publicado (separado da suíte offline), execute:

```bash
RUMO_API_TOKEN="<token-de-producao>" python scripts/smoke_test_producao.py
```

### 4.2. Build estrito da GitPage

```bash
pip install -r requirements-docs.txt
mkdocs build --strict
```

---

## 5. Implantação em nuvem (Deploy)

A arquitetura de produção da Entrega 6 executa o **back-end completo em uma VM Azure (`vm-rumo-api`, `Standard_B2s_v2` · `2 vCPU / 8 GiB RAM`, Ubuntu 24.04 LTS, região `chilecentral`, Azure for Students sem cartão de crédito)** — rodando continuamente (sem *cold start*) a **busca híbrida completa (`ChromaDB` + `BAAI/bge-m3` + `BM25`)** e o classificador **`LiquidAI/d1-omni-600M`** — atrás de um proxy reverso **Caddy** com TLS automático (Let's Encrypt) em **`https://rumo-api-fcte.chilecentral.cloudapp.azure.com`**, integrado server-to-server ao portal **FcteMapping** ([Muniz2811/FcteMapping#6](https://github.com/Muniz2811/FcteMapping/pull/6)).

*(Nota de decisões de infraestrutura: o Hugging Face Spaces passou a exigir plano PRO pago para Docker Spaces em julho de 2026; o Azure Container Apps apresentou erro `403 Forbidden` em pulls anônimos do GHCR na região disponível. A VM Azure resolveu ambos os bloqueios, eliminou cold starts e permitiu atualização automática via Watchtower.)*

### 5.1. Imagem Docker em 2 camadas (GHCR) e atualização contínua (Watchtower)

Para reduzir o tempo de publicação no GitHub Actions de ~`60 min` para **`~2–3 min`** por PR, o empacotamento foi dividido em duas imagens no GHCR:

1. **Imagem base pesada ([`Dockerfile.base`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/Dockerfile.base) + [`.github/workflows/docker-base.yml`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/.github/workflows/docker-base.yml)):** publica `ghcr.io/maykonjuso/residencia-grupo-4-base:latest` contendo Python 3.12, `torch` CPU-only, `libsndfile1`, `chromadb`, `sentence-transformers` e os pesos pré-baixados de **`BAAI/bge-m3`** e **`LiquidAI/d1-omni-600M`**. Só precisa ser reconstruída quando `requirements-docker.txt` muda.
2. **Imagem da aplicação ([`Dockerfile`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/Dockerfile) + [`.github/workflows/docker-api.yml`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/.github/workflows/docker-api.yml)):** herda da imagem base, copia `rag/`, gera/valida o índice `ChromaDB`, define `TZ=BRT3`, roda como UID `1000` (não-root) com `--limit-concurrency 32 --timeout-keep-alive 15` e `HEALTHCHECK` em `/saude`, publicando `ghcr.io/maykonjuso/residencia-grupo-4-api:latest` automaticamente a cada merge na `main`.

Na VM `vm-rumo-api`, três containers operam em conjunto:

| Container | Imagem | Papel em produção |
|---|---|---|
| **`rumo-api`** | `ghcr.io/maykonjuso/residencia-grupo-4-api:latest` | API FastAPI na porta interna `8000`, busca híbrida + `d1-omni`, LLM Groq (`openai/gpt-oss-20b`), `RUMO_API_TOKEN` global e `RUMO_RATE_LIMIT_PERGUNTAR=120` |
| **`caddy`** | `caddy:2-alpine` | Proxy reverso nas portas `80`/`443` com certificado TLS automático (Let's Encrypt) para `rumo-api-fcte.chilecentral.cloudapp.azure.com` |
| **`watchtower`** | `containrrr/watchtower` | Verifica o GHCR a cada `120 s` (`--cleanup --interval 120 rumo-api`) e recria `rumo-api` automaticamente preservando variáveis de ambiente quando há nova imagem na `main` |

<p class="legenda">Tabela 2. Stack de containers em produção na VM Azure (<code>vm-rumo-api</code>).</p>

Exemplo de inicialização dos containers na VM:

```bash
# 1. Subir a API conectada à rede do Caddy
docker run -d --name rumo-api --network rumo-net --restart unless-stopped \
  -e RUMO_BUSCA=hibrido \
  -e RUMO_USAR_D1=1 \
  -e RUMO_PREAQUECER_D1=1 \
  -e RUMO_CARDAPIO_AUTO_FETCH=1 \
  -e RUMO_LLM_BACKEND=openai \
  -e RUMO_OPENAI_URL=https://api.groq.com/openai/v1 \
  -e RUMO_OPENAI_MODEL=openai/gpt-oss-20b \
  -e RUMO_OPENAI_TIMEOUT=25 \
  -e RUMO_OPENAI_KEY="<SUA_CHAVE_GROQ>" \
  -e RUMO_API_TOKEN="<TOKEN_BEARER_PRODUCAO>" \
  -e RUMO_RATE_LIMIT_PERGUNTAR=120 \
  -e RUMO_CORS_ORIGINS="*" \
  ghcr.io/maykonjuso/residencia-grupo-4-api:latest

# 2. Acompanhar logs JSON estruturados (sem PII) em tempo real
sudo docker logs -f rumo-api
```

### 5.2. Integração com o front-end (FcteMapping)

O portal **FcteMapping** ([`Muniz2811/FcteMapping`](https://github.com/Muniz2811/FcteMapping)) conecta-se server-to-server à API do RUmo via `backend/rumo.py` e `backend/consultas_rag.py` usando duas variáveis de ambiente no servidor:

```env
RUMO_API_URL=https://rumo-api-fcte.chilecentral.cloudapp.azure.com
RUMO_API_TOKEN=<token-compartilhado-entre-servidores>
```

Dessa forma, o token nunca chega ao navegador e todas as rotas protegidas do RUmo respondem `HTTP 401` a chamadas externas sem autenticação.

### 5.3. Alternativas leves (Render e Vercel)

- **Render (`render.yaml`):** perfil leve (`512 MB` RAM, `RUMO_BUSCA=bm25`, `RUMO_USAR_D1=0`, `healthCheckPath: /saude`) mantido como fallback contínuo.
- **Vercel (`rag/vercel.json`):** fallback serverless somente `BM25` (`RUMO_BUSCA=bm25`, `RUMO_USAR_D1=0`, `RUMO_CARDAPIO_AUTO_FETCH=0`), dentro do limite de `250 MB`.

### 5.4. GitPage (GitHub Pages)

Publicada automaticamente pelo workflow [`.github/workflows/pages.yml`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/.github/workflows/pages.yml) a cada push na branch `main`, executando `mkdocs build --strict`.

---

## 6. Ambiente implantado e checklist pós-deploy

Validação executada em **07/12/2026** com `scripts/smoke_test_producao.py` contra a VM em produção e testes ponta a ponta via **FcteMapping** (`http://localhost:8000/api/chat` → VM Azure):

| Item de implantação | Valor / Evidência verificada |
|---|---|
| **URL pública da API (`/saude`)** | `https://rumo-api-fcte.chilecentral.cloudapp.azure.com/saude` |
| **Interface integrada (Front-end)** | Portal **FcteMapping** ([Muniz2811/FcteMapping#6](https://github.com/Muniz2811/FcteMapping/pull/6) mergeado), conectado via `RUMO_API_URL` + `RUMO_API_TOKEN` |
| **Infraestrutura de produção** | Azure VM `vm-rumo-api` (`Standard_B2s_v2`, 2 vCPU / 8 GiB, `chilecentral`) + `caddy:2-alpine` (HTTPS) + `containrrr/watchtower` + GHCR (`sha256:0e9c51ef...`) + Groq (`openai/gpt-oss-20b`) + GitHub Pages |
| **Data e estado do deploy validado** | `07/12/2026` · PRs `#142`, `#144`, `#146` e `#148` em produção |
| **Smoke test `GET /saude`** | `HTTP 200` · `status: "ok"`, `busca: "hibrido"`, `classificador: LiquidAI/d1-omni-600M (carregado: true)`, `chunks: 2001`, `cardapio_semanal: true` |
| **Autenticação Bearer global** | `GET /grafo` sem token → `HTTP 401`; `POST /cardapio/atualizar` sem token → `HTTP 401`; rotas autenticadas → `HTTP 200` |
| **Smoke test `POST /perguntar`** | Composta RU (`backend=openai`, `degradado=false`, `aprovado=true`, `1,86 s` via FcteMapping) e Fluxo `FGA0314` (`HTTP 200`), citações `[1]`/`[2]` válidas |
| **Smoke test OWASP & Privacidade** | Pergunta só espaços → `422`; `/grafo?curso=medicina` → `404`; PDF corrompido em `/privacidade/extrair` → `200` (`pdf_invalido`, sem `500`); `Cache-Control: no-store` e `X-Content-Type-Options: nosniff` ativos |
| **Smoke test CORS e `/docs` (`rag/smoke_cors.sh`)** | `[A preencher: "Tudo certo." com a URL da API e a origem final do front]` |
| **Resultado consolidado** | **`22/22` verificações aprovadas (`0` falhas)** em `scripts/smoke_test_producao.py` |

<p class="legenda">Tabela 3. Verificação pós-deploy do ambiente implantado na Entrega 6.</p>

### 6.1. Smoke test de CORS e `/docs` (OWASP API8 · `#143`)

Depois de trocar `RUMO_CORS_ORIGINS=*` pela origem final do front-end e definir `RUMO_DOCS_ATIVO=0`
no container, rode:

```bash
cd rag
./smoke_cors.sh https://<url-da-api> https://<origem-do-front> docs-desligado
```

O script confere que a API está no ar, que só a origem do front recebe
`Access-Control-Allow-Origin`, que uma origem estranha é barrada, que os cabeçalhos de
segurança estão presentes e que `/docs`, `/redoc` e `/openapi.json` não ficam abertos ao público (404 com `RUMO_DOCS_ATIVO=0`, ou 401 quando o `RUMO_API_TOKEN` barra a rota antes). Termina com
`Tudo certo.` (código 0) ou com a lista do que falhou (código 1). O mesmo comportamento é
coberto em `rag/testes/test_cors_docs.py`, que roda no CI.

---

??? abstract "Histórico de revisão"

    | Data | Versão | Descrição | Autor |
    | :---: | :---: | --- | --- |
    | 02/12/2026 | 1.0 | Guia de execução local, testes automatizados, deploy no Render/Vercel e template de validação pós-deploy da Entrega 6 | Grupo 04 |
    | 04/12/2026 | 1.1 | Arquitetura de deploy final: Hugging Face Spaces Docker (16 GB RAM, busca híbrida + `LiquidAI/d1-omni-600M`) para o back-end e Vercel para o front-end (PR #127) | Grupo 04 |
    | 04/12/2026 | 1.2 | Migração do deploy gratuito do back-end para Azure Container Apps (Azure for Students · 4 vCPU / 8 GiB, GHCR, sem cartão) após restrição PRO no HF Spaces Docker (PR #127) | Grupo 04 |
    | 04/12/2026 | 1.3 | Documentação da rotina de atualização contínua da Azure Container App (CD automático via `AZURE_CREDENTIALS` e `az containerapp update` manual) | Grupo 04 |
    | 04/12/2026 | 1.4 | Atualização do CD automático para OIDC sem senha (`id-rumo-github-deploy`) e região `chilecentral` compatível com política Azure for Students | Grupo 04 |
    | 07/12/2026 | 1.5 | Atualização da arquitetura real de produção (VM Azure `Standard_B2s_v2` + Caddy HTTPS + Watchtower + GHCR em 2 camadas + Groq `openai/gpt-oss-20b` + FcteMapping) e evidências de 22/22 smoke tests (#135) | Grupo 04 |
    | 07/12/2026 | 1.6 | `RUMO_DOCS_ATIVO=0` no deploy e smoke test de CORS e `/docs` (`rag/smoke_cors.sh`, `#143`) | Kyara Esteves |
