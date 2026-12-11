# Entrega 6 · Aplicação Funcional End-to-End

**Semana 6 do Challenge 2.** Foco desta etapa, segundo o enunciado: *construção da primeira Aplicação Funcional End-to-End, integrando os componentes desenvolvidos ao longo do desafio em uma solução única e utilizável, com foco em integração, estabilidade e demonstração de ponta a ponta*, com envio para a pasta da equipe no Teams (canal **`4_Second Challenge`**) até **segunda-feira (07/12/2026), às 8h00**.

!!! success "Status desta documentação"
    Todos os componentes obrigatórios da Entrega 6 estão implementados, integrados e validados em produção: back-end FastAPI completo com busca híbrida (`ChromaDB` + `BAAI/bge-m3` + `BM25`) e `LiquidAI/d1-omni-600M` em **VM Azure (`Standard_B2s_v2`, 2 vCPU / 8 GiB RAM)** com HTTPS automático (**Caddy**), atualização contínua (**Watchtower** + imagem Docker em 2 camadas no **GHCR**), inferência **Groq** (`openai/gpt-oss-20b`), autenticação **Bearer global** (`RUMO_API_TOKEN`) e hardening OWASP, integrados ao portal **FcteMapping** ([Muniz2811/FcteMapping#6](https://github.com/Muniz2811/FcteMapping/pull/6)).

---

## 1. Escopo e checklist do que foi pedido

### Componentes obrigatórios

- [x] **Interface (FcteMapping):** o front-end do RUmo é o portal FcteMapping (React + Vite, *mobile-first*, sem login), ligado ao RUmo por uma ponte no back-end (`backend/rumo.py` e `backend/consultas_rag.py`, [Muniz2811/FcteMapping#6](https://github.com/Muniz2811/FcteMapping/pull/6) mergeado) que mantém `RUMO_API_TOKEN` no servidor: Milton com fontes e `Trace`, cartão proativo, RU com Monta-Prato, Minha Semana com alertas, Fluxograma com oferta 2026.2 e personas (#125). ([Ver interface](interface-fctemapping.md))
- [x] **Pipeline RAG:** extração de PDFs/HTMLs/tabelas (`extracao.py`), chunking estruturado (`chunking.py`), recuperação híbrida vetorial + léxica com fusão RRF (`indice.py`), reescrita/decomposição de consultas compostas com `LiquidAI/d1-omni-600M` (`reescrita.py`) e geração com verificador determinístico de fidelidade (`geracao.py`). ([Ver arquitetura](arquitetura-e-stack.md))
- [x] **Banco vetorial:** `ChromaDB` (índice HNSW, distância cosseno) com embeddings `BAAI/bge-m3` (`1.024` dimensões) combinado a índice léxico `BM25` sobre `2.001` chunks de `56` fontes indexadas (`58` documentos oficiais cadastrados em `rag/catalogo.yaml`, ficando fora do RAG a `F56` em JSON estruturado e a `F60` no grafo curricular). ([Ver arquitetura](arquitetura-e-stack.md))
- [x] **Integração com LLM:** suporte unificado a execução local (`Qwen2.5-7B-Instruct` via `transformers`/`hf` ou `ollama`), API externa compatível com OpenAI — em produção via **Groq** (`openai/gpt-oss-20b`, latência ~`1,4–1,9 s`) — com bloqueio LGPD para dados pessoais e modo determinístico `extrativo` como fallback seguro. ([Ver stack](arquitetura-e-stack.md#stack-tecnologica-utilizada))
- [x] **Workflow multiagente multimodal:** `Orquestrador` com decomposição, roteamento híbrido, execução paralela de `Agente RU` e `Agente Fluxo`, validação factual ativa (`Agente Validador`) e composição (`Sintetizador`), integrando Texto, PDF oficial + leitura visual de alergênicos (`#55`), oferta SIGAA (`#56`), calendário (`#57`), Minha Semana (`#59`) e upload efêmero LGPD (`#60`). ([Ver arquitetura](arquitetura-e-stack.md))
- [x] **Logs de monitoramento (validados em produção):** middleware HTTP de logs estruturados JSON sem PII (`middleware_log_estruturado`, 1 linha por requisição com `X-Request-Id`, `latencia_ms`, `backend_efetivo`, `degradado`, `erro_tipo`), `Trace` por consulta (`POST /perguntar?trace=true`) e telemetria operacional em `GET /saude`, com amostras reais coletadas em produção na VM Azure. ([Ver monitoramento e erros](monitoramento-e-erros.md))
- [x] **Tratamento básico de erros e hardening OWASP:** fallback automático de backend LLM (`_executar_com_fallback()`), degradação graciosa por agente em perguntas compostas, autenticação Bearer global (`401`), rate limiting por IP (`429`), limite de payload de `256 KB` (`413`), validação Pydantic (`422`), `404` em curso inexistente, recusa segura fora da base (`RN-03`), recusa controlada de PDFs inválidos (`#60`), bloqueio de PII em pergunta livre e proteção com cooldown contra falhas de scraping do RU. ([Ver monitoramento e erros](monitoramento-e-erros.md#tratamento-basico-de-erros))

### Documentação técnica

- [x] **Arquitetura de alto nível da solução:** visão ponta a ponta conectando interface, API HTTP, orquestrador multiagente multimodal, ferramentas determinísticas, banco vetorial e LLM. ([Ver arquitetura e stack](arquitetura-e-stack.md))
- [x] **Referência da API do back-end:** contrato completo de todas as 15 rotas HTTP em `rag/rumo_rag/api.py`, autenticação Bearer global, CORS (`X-Request-Id`), cabeçalhos de segurança OWASP, variáveis de ambiente e payloads de requisição/resposta. ([Ver API do back-end](api-backend.md))
- [x] **Stack tecnológica utilizada:** inventário consolidado de bibliotecas, modelos, persistência, testes e hospedagem. ([Ver stack tecnológica](arquitetura-e-stack.md#stack-tecnologica-utilizada))
- [x] **Instruções para execução e implantação:** passo a passo reproduzível para ambiente local (leve e completo), suíte automatizada (`415` testes Python + Node + `scripts/smoke_test_producao.py`) e deploy em produção em **VM Azure (`Standard_B2s_v2` · `2 vCPU / 8 GiB`, Azure for Students) + Caddy HTTPS + Watchtower + GHCR em 2 camadas** integrado ao **FcteMapping**, com evidências pós-deploy (`22/22` smoke tests aprovados). ([Ver execução e implantação](execucao-e-implantacao.md))

### Demonstração

- [x] **Jornada completa do usuário:** roteiro executado ponta a ponta no `FcteMapping` conectado à API em produção (`https://rumo-api-fcte.chilecentral.cloudapp.azure.com`), com respostas reais, `Trace` de execução, citações `[n]` e validações de segurança. ([Ver demonstração](demonstracao.md))
- [x] **Evidência da integração entre entregas anteriores:** matriz vinculando Entregas 1 a 5 à aplicação ponta a ponta da Entrega 6 com evidências verificadas. ([Ver demonstração](demonstracao.md#evidencias-de-integracao-entre-as-entregas))

---

## 2. Panorama de maturidade dos componentes

| Componente obrigatório | Estado atual | Base entregue e validada em produção | Evidência principal |
|---|---|---|---|
| **Interface** | **Integrada (FcteMapping)** | Portal FcteMapping + ponte `/api/rumo/*` ([Muniz2811/FcteMapping#6](https://github.com/Muniz2811/FcteMapping/pull/6) mergeado); protótipo `rag/web/` mantido | Chat `/api/chat` + telas RU, Grade, Fluxo e Perfil testados contra a VM Azure |
| **Pipeline RAG** | **Em produção** | `extracao.py`, `chunking.py`, `indice.py`, `reescrita.py`, `geracao.py` | Respostas ancoradas em `F04`/`F99`/`F01`–`F56` com `valores_sem_fonte = []` |
| **Banco vetorial** | **Em produção** | `ChromaDB` (`BAAI/bge-m3`) + `BM25` (`RRF`) sobre `2.001` chunks (`56` fontes) | Empacotado em imagem Docker de 2 camadas (`Dockerfile.base` + `Dockerfile`) no GHCR |
| **Integração com LLM** | **Em produção** | Groq (`openai/gpt-oss-20b`), suporte local `hf`/`ollama` + fallback `extrativo` + bloqueio LGPD | Latência warm `1,4–1,9 s` em produção (`backend=openai`, `degradado=false`) |
| **Workflow multiagente multimodal** | **Em produção** | `Orquestrador` (`LiquidAI/d1-omni-600M`), `Agente RU`, `Agente Fluxo`, `Agente Validador`, `Sintetizador`, alergênicos, SIGAA (`/turmas`), calendário, `#59`/`#60`, `/grafo` e `/proativo` | Pergunta composta de RU decomposta pelo `d1-omni` e validada sem alucinação |
| **Logs de monitoramento** | **Em produção** | Middleware JSON sem PII (`X-Request-Id` em `stdout`), `GET /saude` (`classificador` + `busca_hibrida_disponivel`) e `Trace` em `/perguntar?trace=true` | Amostras reais capturadas via `sudo docker logs rumo-api` ([ver logs](monitoramento-e-erros.md)) |
| **Tratamento básico de erros** | **Em produção** | Bearer global (`401`), rate limit (`429`), limite `256 KB` (`413`), Pydantic (`422`), `404`, fallback LLM, recusa segura e PDF corrompido (`200` sem `500`) | `22/22` verificações aprovadas em `scripts/smoke_test_producao.py` + `415` testes offline |

<p class="legenda">Tabela 1. Diagnóstico de maturidade dos componentes obrigatórios da Entrega 6.</p>

---

## 3. Navegação da Entrega 6

1. [Arquitetura e stack tecnológica](arquitetura-e-stack.md): Arquitetura de alto nível end-to-end, mapa de endpoints do back-end, fluxo de navegação/UX e stack tecnológica completa.
2. [Referência da API do back-end](api-backend.md): Especificação completa dos 15 endpoints HTTP (`FastAPI`), schemas de entrada/saída, autenticação, CORS (`X-Request-Id`), variáveis de ambiente e logs estruturados.
3. [Monitoramento e tratamento de erros](monitoramento-e-erros.md): Telemetria (`GET /saude`), traces, middleware de logs estruturados JSON sem PII e matriz de tratamento de falhas no back-end e na interface.
4. [Execução e implantação](execucao-e-implantacao.md): Guias de execução local (modo leve e completo), testes automatizados (`415` testes + smoke test de produção), deploy em VM Azure (`Standard_B2s_v2`) com Caddy + Watchtower + GHCR em 2 camadas e validação pós-deploy.
5. [Interface (FcteMapping)](interface-fctemapping.md): Decisão do E8, ponte com o RUmo e critérios de aceite das telas.
6. [Demonstração end-to-end](demonstracao.md): Jornada completa do usuário executada em produção e matriz de evidências integrando as Entregas 1 a 6.

---

??? abstract "Histórico de revisão"

    | Data | Versão | Descrição | Autor |
    | :---: | :---: | --- | --- |
    | 02/12/2026 | 1.0 | Estrutura inicial da Entrega 6 (Aplicação Funcional End-to-End), consolidando componentes prontos e templates para UX, logs e demonstração | Grupo 04 |
    | 02/12/2026 | 1.1 | Adição da página de referência completa da API HTTP do back-end (`api-backend.md`) na Entrega 6 | Grupo 04 |
    | 04/12/2026 | 1.2 | Sincronização do checklist, panorama de maturidade e navegação com as 15 rotas da API, middleware JSON sem PII e deploy Docker no Hugging Face Spaces (PR #127) | Grupo 04 |
    | 04/12/2026 | 1.3 | Atualização do provedor gratuito do back-end para Azure Container Apps (Azure for Students · 4 vCPU / 8 GiB + GHCR) (PR #127) | Grupo 04 |
    | 07/12/2026 | 1.4 | Interface: FcteMapping como front-end do RUmo (E8), checklist e panorama atualizados | Grupo 04 |
    | 07/12/2026 | 1.5 | Fechamento da Entrega 6 (#135): produção em VM Azure (`vm-rumo-api` + Caddy + Watchtower + Groq), Bearer global, logs reais e jornada E2E validada | Grupo 04 |
    | 09/12/2026 | 1.6 | Alinhamento da contagem da base para 58 fontes cadastradas (56 indexadas em 2.001 chunks; F56 em JSON e F60 no grafo curricular) | Grupo 04 |
