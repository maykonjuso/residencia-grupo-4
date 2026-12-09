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

A arquitetura recomendada de produção na Entrega 6 separa o **back-end completo em Azure Container Apps (Azure for Students · perfil Consumption `4 vCPU / 8 GiB RAM`, *scale to zero*, sem cartão de crédito)** — rodando a **busca híbrida completa (`ChromaDB` + `BAAI/bge-m3` + `BM25`)** e o classificador real **`LiquidAI/d1-omni-600M`** — do **front-end React + Vite hospedado na Vercel**. *(Nota: o Hugging Face Spaces passou a exigir assinatura paga PRO para novos Spaces Docker/Gradio a partir de julho de 2026; o Azure for Students mantém custo zero via e-mail acadêmico da UnB.)*

### 5.1. Azure Container Apps via Azure for Students (Back-end completo recomendado)

O repositório inclui [`Dockerfile`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/Dockerfile), [`.dockerignore`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/.dockerignore), [`requirements-docker.txt`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/requirements-docker.txt) e o workflow [`.github/workflows/docker-api.yml`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/.github/workflows/docker-api.yml), calibrados para o perfil **Consumption (`4 vCPU / 8 GiB RAM`)** da Azure Container Apps (limite de imagem de `8 GB`, *scale to zero*, cota gratuita mensal de `180k` vCPU-s / `360k` GiB-s / `2M` requisições + US$ 100 de crédito estudantil sem cartão):

- **Porta, usuário e healthcheck:** respeita `$PORT` (padrão `8000`), executa como UID `1000` (não-root) com escrita liberada em `rag/dados/` (para sincronização do `cardapio_semanal.json`) e inclui `HEALTHCHECK` em `/saude`.
- **Dependências CPU-only:** instala `torch` e `torchvision` do índice CPU da PyTorch + `libsndfile1` (necessário para `soundfile` do `LiquidAI/d1-omni-600M`), `chromadb`, `sentence-transformers`, `pdfplumber` e `pillow`.
- **Cache de modelos e índice no build:** `ARG PREBAIXAR_MODELOS=1` pré-baixa `BAAI/bge-m3` e `LiquidAI/d1-omni-600M` antes de copiar `rag/` (aproveitando o cache de camadas do Docker e eliminando downloads de rede nos *cold starts* do *scale to zero*), e `ARG PREINDEXAR_CHROMA=1` gera `rag/dados/chroma_bge-m3` caso não esteja presente. `RUMO_PREAQUECER_D1=1` pré-carrega o classificador em segundo plano no `lifespan` sem atrasar a sonda de saúde.
- **Publicação gratuita da imagem (`ghcr.io`):** ao fazer merge na `main` (ou disparar manualmente em *Actions → Publicar imagem Docker da API (GHCR)*), o GitHub Actions gera a imagem `linux/amd64` e publica em `ghcr.io/maykonjuso/residencia-grupo-4-api:latest` sem custo de *Azure Container Registry*.
- **Provisionamento pela Azure CLI (ou Azure Cloud Shell no navegador):**

```bash
# 1. Login na conta Azure for Students (sem cartão de crédito)
az login
az extension add --name containerapp --upgrade

# 2. Grupo de recursos e ambiente Container Apps (perfil Consumption suporta até 4 vCPU / 8 GiB)
# Obs.: assinaturas Azure for Students restringem regiões via política "Allowed resource deployment regions"
# (consulte com `az policy assignment list`). Ex.: chilecentral ou northcentralus.
REGIAO="chilecentral"
az group create --name rg-rumo --location "$REGIAO"
az containerapp env create --name env-rumo --resource-group rg-rumo --location "$REGIAO"

# 3. Criar o container da API puxando a imagem pública do GHCR (scale to zero: min-replicas 0)
az containerapp create \
  --name rumo-api \
  --resource-group rg-rumo \
  --environment env-rumo \
  --image ghcr.io/maykonjuso/residencia-grupo-4-api:latest \
  --workload-profile-name Consumption \
  --cpu 4 --memory 8Gi \
  --min-replicas 0 --max-replicas 1 \
  --ingress external --target-port 8000 \
  --secrets rumo-openai-key="<SUA_CHAVE_OPENROUTER>" \
  --env-vars \
    RUMO_BUSCA=hibrido \
    RUMO_USAR_D1=1 \
    RUMO_PREAQUECER_D1=1 \
    RUMO_CARDAPIO_AUTO_FETCH=1 \
    RUMO_LLM_BACKEND=openai \
    RUMO_OPENAI_URL=https://openrouter.ai/api/v1 \
    RUMO_OPENAI_MODEL=nvidia/nemotron-3.5-lightning:free \
    RUMO_OPENAI_TIMEOUT=25 \
    RUMO_OPENAI_KEY=secretref:rumo-openai-key \
    RUMO_CORS_ORIGINS=https://<seu-front>.vercel.app \
    RUMO_DOCS_ATIVO=0

# 4. Consultar a URL HTTPS pública gerada e acompanhar os logs JSON em stdout
az containerapp show --name rumo-api --resource-group rg-rumo --query properties.configuration.ingress.fqdn -o tsv
az containerapp logs show --name rumo-api --resource-group rg-rumo --follow
```

*(Opcional: adicione `--secrets rumo-api-token="<TOKEN>"` e `RUMO_API_TOKEN=secretref:rumo-api-token` para exigir autenticação Bearer em `POST /perguntar`. Caso prefira não usar GHCR, também é possível compilar com `az acr build` em um Azure Container Registry Basic usando o mesmo `Dockerfile`.)*

- **Atualização contínua do contêiner após mudanças na `main`:**
  - **CD automático via OIDC sem senha (recomendado):** o workflow [`.github/workflows/docker-api.yml`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/.github/workflows/docker-api.yml) possui um job condicional `deploy-azure` que atualiza automaticamente a Azure Container App com a tag imutável `sha-<7chars>` quando os 3 secrets **`AZURE_CLIENT_ID`**, **`AZURE_TENANT_ID`** e **`AZURE_SUBSCRIPTION_ID`** estiverem cadastrados em *Settings → Secrets and variables → Actions* (com suporte opcional às *Variables* `AZURE_RESOURCE_GROUP`, padrão `rg-rumo`, e `AZURE_CONTAINER_APP`, padrão `rumo-api`, e fallback para `AZURE_CREDENTIALS`). Para criar a Managed Identity + credencial federada uma única vez no Azure Cloud Shell:

```bash
REGIAO="chilecentral"
SUB_ID=$(az account show --query id -o tsv)
TENANT_ID=$(az account show --query tenantId -o tsv)

az identity create --name id-rumo-github-deploy --resource-group rg-rumo --location "$REGIAO"
CLIENT_ID=$(az identity show --name id-rumo-github-deploy --resource-group rg-rumo --query clientId -o tsv)
PRINCIPAL_ID=$(az identity show --name id-rumo-github-deploy --resource-group rg-rumo --query principalId -o tsv)

az role assignment create \
  --assignee-object-id "$PRINCIPAL_ID" \
  --assignee-principal-type ServicePrincipal \
  --role Contributor \
  --scope "/subscriptions/$SUB_ID/resourceGroups/rg-rumo"

az identity federated-credential create \
  --name github-main \
  --identity-name id-rumo-github-deploy \
  --resource-group rg-rumo \
  --issuer "https://token.actions.githubusercontent.com" \
  --subject "repo:maykonjuso/residencia-grupo-4:ref:refs/heads/main" \
  --audiences "api://AzureADTokenExchange"

printf "AZURE_CLIENT_ID=%s\nAZURE_TENANT_ID=%s\nAZURE_SUBSCRIPTION_ID=%s\n" "$CLIENT_ID" "$TENANT_ID" "$SUB_ID"
```

  - **Atualização manual (sem secret no GitHub):** após o workflow publicar a nova imagem no GHCR, basta criar uma nova revisão apontando para a tag do commit (ou forçar `:latest` com `--revision-suffix`):

```bash
az containerapp update \
  --name rumo-api \
  --resource-group rg-rumo \
  --image ghcr.io/maykonjuso/residencia-grupo-4-api:sha-<7chars>
```

### 5.2. Vercel (Front-end React + Vite e fallback leve da API)

- **Uso principal na Entrega 6:** hospedar a interface web *mobile-first* apontando `VITE_API_URL` para o domínio HTTPS da Azure Container App (`https://rumo-api.<regiao>.azurecontainerapps.io`).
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
| **Provedor utilizado** | `[A preencher: Azure Container Apps + Vercel + GitHub Pages]` |
| **Data e commit do deploy validado** | `[A preencher]` |
| **Smoke test `GET /saude`** | `[A preencher: HTTP 200, status ok, chunks = ...]` |
| **Smoke test `POST /perguntar`** | `[A preencher: resposta com [n] e valores_sem_fonte = []]` |
| **Smoke test `POST /minha-semana` + upload LGPD** | `[A preencher: 4 campos extraídos em memória, dia sem aula explícito]` |
| **Smoke test CORS e `/docs` (`rag/smoke_cors.sh`)** | `[A preencher: "Tudo certo." com a URL da API e a origem final do front]` |

<p class="legenda">Tabela 2. Template de verificação do ambiente implantado na Entrega 6.</p>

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
    | 07/12/2026 | 1.5 | `RUMO_DOCS_ATIVO=0` no deploy e smoke test de CORS e `/docs` (`rag/smoke_cors.sh`, `#143`) | Kyara Esteves |
