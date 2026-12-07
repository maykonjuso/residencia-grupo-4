# Entrega 6 · Aplicação Funcional End-to-End

**Semana 6 do Challenge 2.** Foco desta etapa, segundo o enunciado: *construção da primeira Aplicação Funcional End-to-End, integrando os componentes desenvolvidos ao longo do desafio em uma solução única e utilizável, com foco em integração, estabilidade e demonstração de ponta a ponta*, com envio para a pasta da equipe no Teams (canal **`4_Second Challenge`**) até **segunda-feira (07/12/2026), às 8h00**.

!!! info "Status desta documentação"
    Os componentes de back-end, RAG, banco vetorial, multiagente multimodal, privacidade, logs estruturados JSON sem PII e empacotamento Docker para nuvem (Azure Container Apps via Azure for Students) já implementados estão documentados com base no estado real do repositório (incluindo a PR #127). Os itens ainda em desenvolvimento nesta semana — em especial a **interface React + Vite na Vercel**, as **amostras reais de logs em produção** e as **evidências finais da jornada ponta a ponta** — estão estruturados como **template (`[A preencher]`)** para atualização progressiva até a entrega.

---

## 1. Escopo e checklist do que foi pedido

### Componentes obrigatórios

- [x] **Interface (FcteMapping):** o front-end do RUmo é o portal FcteMapping (React + Vite, *mobile-first*, sem login), ligado ao RUmo por uma ponte no back-end que mantém o token no servidor: Milton com fontes e `Trace`, cartão proativo, RU com Monta-Prato, Minha Semana com alertas, Fluxograma com oferta 2026.2 e personas (#125). Deploy final na [#135](https://github.com/maykonjuso/residencia-grupo-4/issues/135). ([Ver interface](interface-fctemapping.md))
- [x] **Pipeline RAG:** extração de PDFs/HTMLs/tabelas (`extracao.py`), chunking estruturado (`chunking.py`), recuperação híbrida vetorial + léxica com fusão RRF (`indice.py`), reescrita/decomposição de consultas compostas (`reescrita.py`) e geração com verificador determinístico de fidelidade (`geracao.py`). ([Ver arquitetura](arquitetura-e-stack.md))
- [x] **Banco vetorial:** `ChromaDB` (índice HNSW, distância cosseno) com embeddings `BAAI/bge-m3` (`1.024` dimensões) combinado a índice léxico `BM25` sobre `2.001` chunks de `56` fontes indexadas (`57` documentos oficiais cadastrados em `rag/catalogo.yaml`, mais `F56` em JSON estruturado). ([Ver arquitetura](arquitetura-e-stack.md))
- [x] **Integração com LLM:** suporte unificado a execução local (`Qwen2.5-7B-Instruct` via `transformers`/`hf` ou `ollama`), API externa compatível com OpenAI/OpenRouter (`openai`) com bloqueio LGPD para dados pessoais e modo determinístico `extrativo` como fallback seguro. ([Ver stack](arquitetura-e-stack.md#stack-tecnologica-utilizada))
- [x] **Workflow multiagente multimodal:** `Orquestrador` com decomposição, roteamento híbrido, execução paralela de `Agente RU` e `Agente Fluxo`, validação factual ativa (`Agente Validador`) e composição (`Sintetizador`), integrando Texto, PDF oficial + leitura visual de alergênicos (`#55`), oferta SIGAA (`#56`), calendário (`#57`), Minha Semana (`#59`) e upload efêmero LGPD (`#60`). ([Ver arquitetura](arquitetura-e-stack.md))
- [x] **Logs de monitoramento (implementado no back-end — amostras de produção em template):** dispõe de middleware HTTP de logs estruturados JSON sem PII (`middleware_log_estruturado`, 1 linha por requisição com `X-Request-Id`, `latencia_ms`, `backend_efetivo`, `degradado`, `erro_tipo`), `Trace` por consulta (`POST /perguntar?trace=true`) e telemetria operacional em `GET /saude` (incluindo `classificador` e `busca_hibrida_disponivel`); o template aguarda apenas a colagem das amostras coletadas em produção. ([Ver monitoramento e erros](monitoramento-e-erros.md))
- [x] **Tratamento básico de erros:** fallback automático de backend LLM (`_executar_com_fallback()`), degradação graciosa por agente em perguntas compostas, validação Pydantic (`422`), autenticação Bearer (`401`), recusa segura fora da base (`RN-03`), recusa controlada de PDFs inválidos ou histórico escolar (`#60`) e proteção com cooldown contra falhas de scraping do RU. ([Ver monitoramento e erros](monitoramento-e-erros.md#tratamento-basico-de-erros))

### Documentação técnica

- [x] **Arquitetura de alto nível da solução:** visão ponta a ponta conectando interface, API HTTP, orquestrador multiagente multimodal, ferramentas determinísticas, banco vetorial e LLM. ([Ver arquitetura e stack](arquitetura-e-stack.md))
- [x] **Referência da API do back-end:** contrato completo de todas as 15 rotas HTTP em `rag/rumo_rag/api.py` (incluindo `/grafo`, `/grafo/progresso`, `/turmas` e `/proativo` da PR #127), autenticação Bearer, CORS (`X-Request-Id`), variáveis de ambiente e payloads de requisição/resposta. ([Ver API do back-end](api-backend.md))
- [x] **Stack tecnológica utilizada:** inventário consolidado de bibliotecas, modelos, persistência, testes e hospedagem. ([Ver stack tecnológica](arquitetura-e-stack.md#stack-tecnologica-utilizada))
- [x] **Instruções para execução e implantação:** passo a passo reproduzível para ambiente local (leve e completo), testes automatizados e deploy do back-end completo em **Azure Container Apps (Azure for Students · `4 vCPU / 8 GiB`, *scale to zero*, sem cartão)** + front-end na **Vercel** (além da alternativa leve no Render), com seção template para URLs e smoke tests do ambiente final. ([Ver execução e implantação](execucao-e-implantacao.md))

### Demonstração

- [ ] **Jornada completa do usuário (template):** roteiro estruturado da entrada da solicitação até a resposta final e ações derivadas, pronto para receber capturas de tela, gravação e saídas reais da interface final. ([Ver demonstração](demonstracao.md))
- [ ] **Evidência da integração entre entregas anteriores (template):** matriz vinculando Entregas 1 a 5 à aplicação ponta a ponta da Entrega 6, pronta para anexar as evidências finais. ([Ver demonstração](demonstracao.md#evidencias-de-integracao-entre-as-entregas))

---

## 2. Panorama de maturidade dos componentes

| Componente obrigatório | Estado atual | Base já entregue no repositório | O que falta fechar na Entrega 6 |
|---|---|---|---|
| **Interface** | **Implementado (FcteMapping)** | Portal FcteMapping + ponte `/api/rumo/*` ([Muniz2811/FcteMapping#6](https://github.com/Muniz2811/FcteMapping/pull/6)); protótipo `rag/web/` mantido | Deploy em produção e evidências (#135) |
| **Pipeline RAG** | **Implementado** | `extracao.py`, `chunking.py`, `indice.py`, `reescrita.py`, `geracao.py` | Conectar na interface final e registrar evidências na demonstração |
| **Banco vetorial** | **Implementado** | `ChromaDB` (`BAAI/bge-m3`) + `BM25` (`RRF`) sobre `2.001` chunks (`56` fontes) | Empacotado no `Dockerfile` / GHCR para Azure Container Apps (pré-indexação no build + fallback seguro para `BM25`) |
| **Integração com LLM** | **Implementado** | `hf`, `ollama`, `openai`/OpenRouter + fallback `extrativo` + bloqueio LGPD | Validar latência e estabilidade no ambiente implantado |
| **Workflow multiagente multimodal** | **Implementado** | `Orquestrador` (`LiquidAI/d1-omni-600M`), `Agente RU`, `Agente Fluxo`, `Agente Validador`, `Sintetizador`, alergênicos, SIGAA (`/turmas`), calendário, `#59`/`#60`, `/grafo` e Milton Proativo (`/proativo`) | Exercitar todas as jornadas via interface unificada |
| **Logs de monitoramento** | **Implementado (back-end) / Template (amostras)** | Middleware JSON sem PII (`X-Request-Id` em `stdout`), `GET /saude` (`classificador` + `busca_hibrida_disponivel`) e `Trace` em `/perguntar?trace=true` | Anexar amostras reais coletadas via `az containerapp logs show` na Azure |
| **Tratamento básico de erros** | **Implementado (back-end) / Template (UI)** | Fallback de LLM, degradação graciosa, `401`/`422`, recusa segura, validação PDF | Estados de erro, carregamento e recusa já no FcteMapping; falta registrar evidências (#135) |

<p class="legenda">Tabela 1. Diagnóstico de maturidade dos componentes obrigatórios da Entrega 6.</p>

---

## 3. Navegação da Entrega 6

1. [Arquitetura e stack tecnológica](arquitetura-e-stack.md): Arquitetura de alto nível end-to-end, mapa de endpoints do back-end, fluxo de navegação/UX e stack tecnológica completa.
2. [Referência da API do back-end](api-backend.md): Especificação completa dos 15 endpoints HTTP (`FastAPI`), schemas de entrada/saída, autenticação, CORS (`X-Request-Id`), variáveis de ambiente e logs estruturados.
3. [Monitoramento e tratamento de erros](monitoramento-e-erros.md): Telemetria (`GET /saude`), traces, middleware de logs estruturados JSON sem PII e matriz de tratamento de falhas no back-end e na interface.
4. [Execução e implantação](execucao-e-implantacao.md): Guias de execução local (modo leve e completo), testes automatizados, deploy Docker na Azure Container Apps (Azure for Students · `4 vCPU / 8 GiB` + GHCR), front-end na Vercel, alternativa Render e template de validação em produção.
5. [Interface (FcteMapping)](interface-fctemapping.md): Decisão do E8, ponte com o RUmo e critérios de aceite das telas.
6. [Demonstração end-to-end](demonstracao.md): Template da jornada completa do usuário, vídeo demonstrativo e matriz de evidências integrando as Entregas 1 a 6.

---

??? abstract "Histórico de revisão"

    | Data | Versão | Descrição | Autor |
    | :---: | :---: | --- | --- |
    | 02/12/2026 | 1.0 | Estrutura inicial da Entrega 6 (Aplicação Funcional End-to-End), consolidando componentes prontos e templates para UX, logs e demonstração | Grupo 04 |
    | 02/12/2026 | 1.1 | Adição da página de referência completa da API HTTP do back-end (`api-backend.md`) na Entrega 6 | Grupo 04 |
    | 04/12/2026 | 1.2 | Sincronização do checklist, panorama de maturidade e navegação com as 15 rotas da API, middleware JSON sem PII e deploy Docker no Hugging Face Spaces (PR #127) | Grupo 04 |
    | 04/12/2026 | 1.3 | Atualização do provedor gratuito do back-end para Azure Container Apps (Azure for Students · 4 vCPU / 8 GiB + GHCR) (PR #127) | Grupo 04 |
    | 07/12/2026 | 1.4 | Interface: FcteMapping como front-end do RUmo (E8), checklist e panorama atualizados | Grupo 04 |
