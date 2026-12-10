# Logs de monitoramento e tratamento de erros

Para cumprir os critérios de estabilidade da Entrega 6 sem violar a política de privacidade (`RN-05` e [`#60`](../entrega-5/privacidade-documentos.md)), o RUmo combina **telemetria operacional sem dados pessoais** e **tratamento defensivo de falhas** em todas as camadas da aplicação.

---

## 1. Logs de monitoramento já implementados

### 1.1. Diagnóstico de saúde (`GET /saude`)

O endpoint `GET /saude` ([`rag/rumo_rag/api.py`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/rag/rumo_rag/api.py)) atua como *health check* oficial (usado inclusive pelo Render em `render.yaml`) e expõe o estado operacional em tempo real:

- `status`, `grupo`, `busca` (`bm25` ou `hibrido`), `backend` e `modelo` ativo;
- `chunks` carregados no índice (`2.001` na base atual) e lista de `agentes` ativos;
- `cardapio_semanal` (booleano) e bloco `cardapio` vindo de `cardapio.estado_sincronizacao()` (`atualizado`, `semana_local`, `status`, `ultima_verificacao_em`, `ultimo_erro`, `ultima_semana_publicada`).

### 1.2. Rastreamento estruturado por consulta (`POST /perguntar?trace=true`)

Cada execução multiagente registra um `Trace` completo (`rag/rumo_rag/agentes/trace.py`), retornado quando `trace=true` (ou `incluir_trace=true`):

- `tempo_ms` total da requisição e tempos individuais por etapa (`tempo_busca_s`, `tempo_geracao_s`, ganho de paralelismo);
- `subperguntas` geradas pelo decompositor e rotas escolhidas por domínio (`ru`, `fluxo`);
- `etapas` e `interacoes` entre `Orquestrador`, `Agente RU`, `Agente Fluxo`, `Agente Validador` e `Sintetizador`;
- `valores_sem_fonte`, `degradado` e lista de `avisos` (por exemplo, acionamento de fallback de backend ou bloqueio de LLM externo por privacidade).

### 1.3. Logs estruturados JSON por requisição (`middleware_log_estruturado`)

O back-end utiliza o módulo padrão `logging` (`rumo.api` e `rumo_rag.coleta.cardapio`) com o middleware HTTP `middleware_log_estruturado` em [`rag/rumo_rag/api.py`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/rag/rumo_rag/api.py) (PR `#127`):

- **1 linha JSON por requisição em `stdout`:** `timestamp`, `request_id` (também devolvido no cabeçalho `X-Request-Id`), `method`, `path`, `status_code`, `latencia_ms`, `backend_efetivo`, `degradado` e `erro_tipo` (apenas o nome da classe de exceção);
- **Bloqueio estrito de PII (`RN-05` / `#60`):** nunca registra `pergunta`, `contexto.perfil`, bytes/texto de PDF enviados a `/privacidade/extrair` nem o cabeçalho `Authorization` (validado em teste automatizado em `test_api.py`);
- registra ainda acionamento do fallback determinístico (`_executar_com_fallback()`), pré-aquecimento do `d1-omni-600M` e status do agendador do cardápio (`_loop_sincronizacao_cardapio()`).

---

## 2. Evidências de monitoramento em produção

As amostras abaixo foram coletadas diretamente da VM em produção (`vm-rumo-api`, `https://rumo-api-fcte.chilecentral.cloudapp.azure.com`) em **07/12/2026** via `sudo docker logs rumo-api`, durante a execução de `scripts/smoke_test_producao.py` e das chamadas ponta a ponta originadas pelo **FcteMapping**.

### 2.1. Amostra real de logs em execução (`stdout` / `rumo-api`)

```json
{"timestamp": "2026-12-07T18:48:03+00:00", "request_id": "6c772beb4afd", "method": "POST", "path": "/perguntar", "status_code": 200, "latencia_ms": 701, "backend_efetivo": "openai", "degradado": false, "erro_tipo": null}
{"timestamp": "2026-12-07T18:48:03+00:00", "request_id": "2026aa9268c4", "method": "POST", "path": "/perguntar", "status_code": 422, "latencia_ms": 0, "backend_efetivo": null, "degradado": null, "erro_tipo": null}
{"timestamp": "2026-12-07T18:48:03+00:00", "request_id": "4720994e9322", "method": "GET", "path": "/grafo", "status_code": 404, "latencia_ms": 0, "backend_efetivo": null, "degradado": null, "erro_tipo": null}
{"timestamp": "2026-12-07T18:48:04+00:00", "request_id": "9ec0f48cfa29", "method": "POST", "path": "/privacidade/extrair", "status_code": 200, "latencia_ms": 1, "backend_efetivo": null, "degradado": null, "erro_tipo": null}
{"timestamp": "2026-12-07T18:48:04+00:00", "request_id": "c94b99a55e10", "method": "POST", "path": "/cardapio/atualizar", "status_code": 401, "latencia_ms": 0, "backend_efetivo": null, "degradado": null, "erro_tipo": null}
{"timestamp": "2026-12-07T18:49:16+00:00", "request_id": "81b91fca1970", "method": "GET", "path": "/cardapio", "status_code": 200, "latencia_ms": 3, "backend_efetivo": null, "degradado": null, "erro_tipo": null}
{"timestamp": "2026-12-07T18:49:18+00:00", "request_id": "7de12c4234ab", "method": "POST", "path": "/perguntar", "status_code": 200, "latencia_ms": 1871, "backend_efetivo": "openai", "degradado": false, "erro_tipo": null}
{"timestamp": "2026-12-07T18:49:36+00:00", "request_id": "a44234a4a67b", "method": "POST", "path": "/perguntar", "status_code": 200, "latencia_ms": 1439, "backend_efetivo": "openai", "degradado": false, "erro_tipo": null}
{"timestamp": "2026-12-07T18:49:40+00:00", "request_id": "45b2c4142b08", "method": "GET", "path": "/saude", "status_code": 200, "latencia_ms": 2, "backend_efetivo": null, "degradado": null, "erro_tipo": null}
```

*(Observa-se que nenhum texto de `pergunta`, token `Authorization`, dado pessoal ou conteúdo de PDF aparece nos logs, em conformidade com `RN-05` e `#60`.)*

### 2.2. Métricas operacionais acompanhadas

| Indicador | Fonte do dado | Valor de referência / meta | Evidência medida em produção (07/12/2026) |
|---|---|---|---|
| **Disponibilidade da API** | `GET /saude` + Docker `HEALTHCHECK` | `HTTP 200`, `status: "ok"` | `HTTP 200` (`healthy`), `latencia_ms: 2–3 ms`, `chunks: 2001`, `busca: "hibrido"`, `d1-omni` carregado |
| **Latência em `/perguntar` (warm)** | Campo `tempo_ms` + log estruturado | `< 5.000 ms` com Groq | `701 ms` (Fluxo determinístico), `1.439 ms` (RU simples), `1.871 ms` (composta RU com decomposição `d1-omni`) |
| **Latência rotas determinísticas** | Log estruturado (`GET /cardapio`, `/grafo`, `/saude`) | `< 100 ms` interno | `2–3 ms` na VM (`248–540 ms` ponta a ponta via HTTPS `chilecentral`) |
| **Taxa de fallback / degradação** | Flag `trace.degradado` e `log.warning` | `< 5%` em condições normais | `0%` (`degradado: false`, `backend_efetivo: "openai"` em todas as consultas validadas) |
| **Fidelidade factual (`valores_sem_fonte`)** | `Agente Validador` | `0` valores sem fonte | `0` valores sem fonte (`aprovado: true` em todas as execuções) |

<p class="legenda">Tabela 1. Métricas operacionais de monitoramento medidas em produção na Entrega 6.</p>

---

## 3. Tratamento básico de erros {#tratamento-basico-de-erros}

### 3.1. Matriz de tratamento já implementado no back-end

| Cenário de falha | Camada | Comportamento atual implementado | Resposta entregue ao cliente |
|---|---|---|---|
| **Token ausente ou inválido** (quando `RUMO_API_TOKEN` está ativo) | Middleware global de autenticação (`api.py`) | Exige `Authorization: Bearer <token>` em **todas** as rotas exceto `GET /`, `GET /saude` e `OPTIONS` (`secrets.compare_digest`) | `HTTP 401` (`Token ausente ou inválido.`) |
| **Excesso de requisições (rate limit)** | Janela deslizante por IP (`api.py`) | Limita `POST /perguntar` (`RUMO_RATE_LIMIT_PERGUNTAR`) e `POST /privacidade/extrair` (`RUMO_RATE_LIMIT_PDF`) | `HTTP 429` com cabeçalho `Retry-After` |
| **Payload JSON acima de `256 KB`** | Middleware de tamanho de corpo (`api.py`) | Bloqueia requisições JSON grandes inclusive com `Transfer-Encoding: chunked` | `HTTP 413` (`Payload excede o limite permitido.`) |
| **Payload malformado, só espaços ou curso inexistente** | FastAPI / Pydantic v2 + validação de catálogo | Rejeita pergunta vazia/espaços (`422`) e curso desconhecido em `/grafo` (`404`) | `HTTP 422` ou `HTTP 404` com mensagem clara |
| **Falha ou timeout do LLM (Groq / OpenRouter / Ollama / HF)** | `api._executar_com_fallback()` | Captura a exceção, registra `log.warning` e reexecuta com `backend="extrativo"` | `HTTP 200` com resposta ancorada em evidências e `backend: "extrativo"` |
| **Falha de um agente em pergunta composta** | `Orquestrador` (`ThreadPoolExecutor`) | Isola a exceção por *worker* e preserva a parte válida do outro agente | `HTTP 200`, `degradado: true` e aviso explícito na parte afetada |
| **Resposta reprovada pelo `Agente Validador`** | `Sintetizador.processar_devolucao()` | Executa no máximo `1` retentativa com feedback; se persistir, aplica recusa | Recusa segura `RN-03` (*"Não encontrei essa informação nas fontes da base."*) |
| **Tentativa de enviar perfil a LLM externo** | `ferramentas.redigir_com_ferramenta()` e `Sintetizador.processar_devolucao()` | Bloqueia `openai`/`openrouter` para `minha_agenda` e trechos `PERFIL` | Resposta determinística (ou recusa segura em devolução), `enviado_llm_externo: false` |
| **PDF inválido, vazio, corrompido ou > `5 MB`** | `api.extrair_comprovante_matricula()` + `privacidade.py` | Valida cabeçalho `%PDF-` e tamanho em RAM; limpa `bytearray` em `finally` | `HTTP 200` com `sucesso: false`, `recusado: true`, `motivo: "pdf_invalido"` |
| **Upload de Histórico Escolar em vez de Comprovante** | `privacidade.detectar_tipo_documento()` | Recusa na entrada sem persistir nada | `HTTP 200` com `recusado: true`, `motivo: "historico_escolar_nao_suportado"` |
| **Dependência PDF ausente no deploy leve (`ImportError`)** | `api.extrair_comprovante_matricula()` | Captura `ImportError` sem derrubar o servidor | `HTTP 503` com `recusado: true`, `motivo: "leitor_pdf_indisponivel"` (ver [API do back-end](api-backend.md)) |
| **Site do RU fora do ar ou cardápio da semana não publicado** | `coleta/cardapio.py` (`sincronizar_semana_atual`) | Aplica lock + cooldown (`3600 s`), registra `ultimo_erro` em `/saude` e nunca inventa pratos | Recusa segura informando ausência de cardápio publicado para a data |

<p class="legenda">Tabela 2. Mecanismos de tratamento de erros implementados no back-end do RUmo.</p>

### 3.2. Tratamento visual de erros na interface (FcteMapping)

Na integração com o portal **FcteMapping** (`frontend/src/shared/rumo.ts`, `backend/rumo.py` e telas `Milton`, `RU`, `Grade` e `Fluxo`), cada falha da **Tabela 2** é tratada sem expor stack traces nem quebrar a navegação:

| Estado na interface | Gatilho | Comportamento visual e ação de recuperação |
|---|---|---|
| **Carregando resposta / upload** | Requisição em andamento (timeout de `20 s`) | Indicador de carregamento com bloqueio de envio duplicado até o retorno |
| **API indisponível / timeout / `5xx`** | Erro de rede ou `503` devolvido pela ponte `backend/rumo.py` | Mensagem amigável de serviço temporariamente indisponível (`ErroRumo`), mantendo abas e dados locais intactos |
| **Limite de requisições (`429`)** | Rate limit atingido na ponte ou na API | Aviso amigável orientando aguardar alguns segundos antes de tentar novamente |
| **Recusa honesta (`RN-03`)** | `encontrou_base: false` | Diferenciação visual entre *"informação ausente nas fontes oficiais"* e erro técnico no chat do Milton |
| **PDF recusado (`#60`)** | `recusado: true` ou documento inválido | Orientação direta para enviar o Comprovante de Matrícula do SIGAA, sem gravar arquivo |
| **Dia sem aula (`#59`)** | `dia_sem_aula: true` em `/minha-semana` | Estado explícito *"Sem aulas cadastradas neste dia"* ou exibição do motivo de feriado oficial |

<p class="legenda">Tabela 3. Estados de erro e recuperação implementados na interface FcteMapping.</p>

## 4. Observabilidade no MLflow (Databricks) e portão de recuperação

### 4.1. Traces por pergunta (`rag/rumo_rag/telemetria.py`)

Com `MLFLOW_TRACKING_URI` definido no `.env` do container, cada `POST /perguntar` vira um trace no experimento `/Shared/rumo-rag` do Databricks compartilhado com o Grupo 09. O trace registra a busca, cada agente (inclusive os que rodam em paralelo), cada ferramenta e cada chamada ao LLM, com tempo e tokens. Sem a variável, nada é enviado (RNF02). O texto da pergunta só entra no trace com `RUMO_TRACE_CONTEUDO=1`, e o perfil do estudante nunca entra (RNF06).

### 4.2. Resumo semanal e avaliação online

Toda segunda-feira, um job no CI do Grupo 09 (FCTE-Campus, workflow *Avaliação online do RAG*) lê os traces da semana e registra no experimento `/Shared/rumo-ci`:

- latência p50, p95 e p99, tokens e custo estimado (US$ 0,075 e US$ 0,30 por milhão de tokens do `gpt-oss-20b` na Groq);
- uma avaliação online com as 32 perguntas-ouro na API publicada: disponibilidade, fonte citada, documento esperado entre as fontes e taxa de degradação para o modo extrativo.

As perguntas da avaliação vão marcadas com o cabeçalho `X-RUmo-Origem: avaliacao`, para não se misturarem ao uso real.

### 4.3. Portão de recuperação no CI

O workflow *Testes automatizados* roda `python -m rumo_rag avaliar --modo bm25` e `rag/avaliacao/scripts/portao_recuperacao.py`, que reprova o PR se hit@1, hit@5 ou MRR caírem abaixo dos mínimos de `rag/avaliacao/limiares_ci.json`. A linha de base, medida em 10/12/2026, é hit@1 0,906, hit@5 1,000 e MRR 0,936. Uma mudança intencional de chunking, catálogo ou BM25 atualiza os mínimos e as tabelas de `docs/entrega-2/avaliacao.md` no mesmo PR.

---

??? abstract "Histórico de revisão"

    | Data | Versão | Descrição | Autor |
    | :---: | :---: | --- | --- |
    | 02/12/2026 | 1.0 | Documentação dos logs atuais, matriz de tratamento de erros do back-end e templates de monitoramento/UI da Entrega 6 | Grupo 04 |
    | 02/12/2026 | 1.1 | Alinhamento do retorno de `ImportError` em `/privacidade/extrair` (`HTTP 503` / `leitor_pdf_indisponivel`) com `api.py` e link para `api-backend.md` | Grupo 04 |
    | 04/12/2026 | 1.2 | Documentação do middleware de logs estruturados JSON sem PII (`X-Request-Id`) implementado no PR #127 | Grupo 04 |
    | 04/12/2026 | 1.3 | Atualização da coleta de amostras de logs em produção (`stdout` / `az containerapp logs show` na Azure Container Apps) | Grupo 04 |
    | 07/12/2026 | 1.4 | Inclusão de amostras reais de logs JSON da VM Azure (`sudo docker logs rumo-api`), métricas medidas, hardening OWASP/Bearer global e estados de erro no FcteMapping (#135) | Grupo 04 |
    | 10/12/2026 | 1.5 | Observabilidade no MLflow/Databricks (traces por pergunta, resumo semanal e avaliação online em `/Shared/rumo-ci`) e portão de recuperação BM25 no CI | Grupo 04 |
