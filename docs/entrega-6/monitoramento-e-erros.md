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

### 1.3. Logs de servidor (`logging` Python)

O back-end utiliza o módulo padrão `logging` (`rumo.api` e `rumo_rag.coleta.cardapio`) para registrar:

- falhas no backend LLM configurado e acionamento do fallback determinístico (`log.warning` em `_executar_com_fallback()`);
- resultados e exceções do agendador periódico de sincronização do cardápio (`_loop_sincronizacao_cardapio()` e `sincronizar_semana_atual()`).
- Em conformidade com `RN-05`, o serviço roda no Render com `--no-access-log` padrão e **nunca** grava texto bruto de comprovantes, CPF, matrícula ou perfil pessoal em disco.

---

## 2. Logs de monitoramento da aplicação (Template — a expandir)

!!! warning "Seção em desenvolvimento — Template a preencher"
    Os itens abaixo definem o formato-alvo para o middleware estruturado de monitoramento de requisições HTTP da Entrega 6 (sem PII) e o espaço para anexar exemplos reais de execução.

### 2.1. Formato-alvo de log estruturado por requisição

- **Campos planejados (JSON por linha em `stdout`):** `timestamp`, `request_id`, `method`, `path`, `status_code`, `latencia_ms`, `backend_efetivo`, `degradado`, `erro_tipo` (apenas nome da classe de exceção, nunca payload pessoal).
- **Campos explicitamente proibidos em log (`RN-05` / `#60`):** `pergunta` com dados identificáveis, `contexto.perfil`, bytes ou texto de PDF enviado a `/privacidade/extrair`, cabeçalho `Authorization`.

### 2.2. Amostra real de logs em execução

```text
[A preencher após ativar o middleware de monitoramento e executar a jornada end-to-end]
```

### 2.3. Métricas operacionais acompanhadas

| Indicador | Fonte do dado | Valor de referência / meta | Evidência na entrega |
|---|---|---|---|
| Disponibilidade da API | `GET /saude` | `HTTP 200`, `status: "ok"` | `[A preencher]` |
| Latência p50 / p95 em `/perguntar` | Campo `tempo_ms` + log estruturado | `[A preencher]` | `[A preencher]` |
| Taxa de fallback / degradação | Flag `trace.degradado` e `log.warning` | `< 5%` em condições normais | `[A preencher]` |
| Fidelidade factual (`valores_sem_fonte`) | `Agente Validador` | `0` valores sem fonte | `[A preencher]` |

<p class="legenda">Tabela 1. Template de métricas operacionais de monitoramento da Entrega 6.</p>

---

## 3. Tratamento básico de erros {#tratamento-basico-de-erros}

### 3.1. Matriz de tratamento já implementado no back-end

| Cenário de falha | Camada | Comportamento atual implementado | Resposta entregue ao cliente |
|---|---|---|---|
| **Token ausente ou inválido** (quando `RUMO_API_TOKEN` está ativo) | `api.exigir_token()` | Comparação em tempo constante (`secrets.compare_digest`) | `HTTP 401` (`Token ausente ou inválido.`) |
| **Payload malformado ou fora de limite** | FastAPI / Pydantic v2 | Validação estrita de tipos e comprimentos (`Pergunta`, `EntradaMinhaSemana`) | `HTTP 422` com detalhamento de campo |
| **Falha ou timeout do LLM (OpenRouter / Ollama / HF)** | `api._executar_com_fallback()` | Captura a exceção, registra `log.warning` e reexecuta com `backend="extrativo"` | `HTTP 200` com resposta ancorada em evidências e `backend: "extrativo"` |
| **Falha de um agente em pergunta composta** | `Orquestrador` (`ThreadPoolExecutor`) | Isola a exceção por *worker* e preserva a parte válida do outro agente | `HTTP 200`, `degradado: true` e aviso explícito na parte afetada |
| **Resposta reprovada pelo `Agente Validador`** | `Sintetizador.processar_devolucao()` | Executa no máximo `1` retentativa com feedback; se persistir, aplica recusa | Recusa segura `RN-03` (*"Não encontrei essa informação nas fontes da base."*) |
| **Tentativa de enviar perfil a LLM externo** | `ferramentas.redigir_com_ferramenta()` e `Sintetizador.processar_devolucao()` | Bloqueia `openai`/`openrouter` para `minha_agenda` e trechos `PERFIL` | Resposta determinística (ou recusa segura em devolução), `enviado_llm_externo: false` |
| **PDF inválido, vazio, corrompido ou > `5 MB`** | `api.extrair_comprovante_matricula()` + `privacidade.py` | Valida cabeçalho `%PDF-` e tamanho em RAM; limpa `bytearray` em `finally` | `HTTP 200` com `sucesso: false`, `recusado: true`, `motivo: "pdf_invalido"` |
| **Upload de Histórico Escolar em vez de Comprovante** | `privacidade.detectar_tipo_documento()` | Recusa na entrada sem persistir nada | `HTTP 200` com `recusado: true`, `motivo: "historico_escolar_nao_suportado"` |
| **Dependência PDF ausente no deploy leve (`ImportError`)** | `api.extrair_comprovante_matricula()` | Captura `ImportError` sem derrubar o servidor | `HTTP 503` com `recusado: true`, `motivo: "leitor_pdf_indisponivel"` (ver [API do back-end](api-backend.md)) |
| **Site do RU fora do ar ou cardápio da semana não publicado** | `coleta/cardapio.py` (`sincronizar_semana_atual`) | Aplica lock + cooldown (`3600 s`), registra `ultimo_erro` em `/saude` e nunca inventa pratos | Recusa segura informando ausência de cardápio publicado para a data |

<p class="legenda">Tabela 2. Mecanismos de tratamento de erros implementados no back-end do RUmo.</p>

### 3.2. Tratamento visual de erros na interface (Template — a preencher)

!!! warning "Seção em desenvolvimento — Template a preencher"
    Após implementar o fluxo de navegação da interface web, preencher abaixo como cada falha da **Tabela 2** é comunicada visualmente ao estudante.

| Estado na interface | Gatilho | Comportamento visual e ação de recuperação |
|---|---|---|
| **Carregando resposta / upload** | Requisição em andamento | `[A preencher: skeleton/spinner e bloqueio de duplo clique]` |
| **API indisponível / timeout** | Erro de rede ou `5xx` | `[A preencher: banner amigável com botão "Tentar novamente"]` |
| **Recusa honesta (`RN-03`)** | `encontrou_base: false` | `[A preencher: destaque neutro diferenciando "sem base oficial" de erro técnico]` |
| **PDF recusado (`#60`)** | `recusado: true` em `/privacidade/extrair` | `[A preencher: orientação clara para enviar Comprovante de Matrícula do SIGAA]` |
| **Dia sem aula (`#59`)** | `dia_sem_aula: true` em `/minha-semana` | `[A preencher: estado explícito "Sem aulas cadastradas neste dia" ou motivo de feriado]` |

<p class="legenda">Tabela 3. Template de estados de erro e recuperação na interface do usuário.</p>

---

??? abstract "Histórico de revisão"

    | Data | Versão | Descrição | Autor |
    | :---: | :---: | --- | --- |
    | 02/12/2026 | 1.0 | Documentação dos logs atuais, matriz de tratamento de erros do back-end e templates de monitoramento/UI da Entrega 6 | Grupo 04 |
    | 02/12/2026 | 1.1 | Alinhamento do retorno de `ImportError` em `/privacidade/extrair` (`HTTP 503` / `leitor_pdf_indisponivel`) com `api.py` e link para `api-backend.md` | Grupo 04 |
