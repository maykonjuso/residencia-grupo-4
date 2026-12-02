# Referência da API do Back-end

Contrato técnico completo da API HTTP atual do **RUmo** ([`rag/rumo_rag/api.py`](https://github.com/maykonjuso/residencia-grupo-4/blob/main/rag/rumo_rag/api.py), FastAPI `v1.0.0`), utilizada pelo protótipo web em `/web`, pela nova interface *mobile-first* da Entrega 6 (descrita em [Arquitetura e stack](arquitetura-e-stack.md)) e pela integração com o portal do [Grupo 09](../visao/escopo-grupos.md) (*FcteMapping*).

!!! tip "Documentação interativa (OpenAPI)"
    Com a API em execução (ver [Execução e implantação](execucao-e-implantacao.md)), o FastAPI expõe automaticamente o Swagger UI em `/docs` e o ReDoc em `/redoc`.

---

## 1. Visão geral, ciclo de vida, autenticação e CORS

- **Aplicação FastAPI:** `rumo_rag.api:app` (`title="RUmo · Grupo 04"`, `version="1.0.0"`).
- **Ciclo de vida (`lifespan`):** quando `RUMO_CARDAPIO_AUTO_FETCH` está ativo (padrão `1`) e `VERCEL` não está definida, inicia a tarefa assíncrona `_loop_sincronizacao_cardapio()`, que sincroniza `cardapio_semanal.json` periodicamente sem bloquear o servidor.
- **Autenticação (`RUMO_API_TOKEN`):**
  - Quando a variável está vazia (padrão local), nenhuma rota exige token.
  - Quando definida, **`POST /perguntar`** e **`POST /cardapio/atualizar`** exigem o cabeçalho `Authorization: Bearer <token>`, validado em tempo constante via `secrets.compare_digest`. Em caso de falha, a API responde **`HTTP 401`** com cabeçalho `WWW-Authenticate: Bearer` e corpo `{"detail": "Token ausente ou inválido."}`.
- **CORS:** origens configuradas por `RUMO_CORS_ORIGINS` (lista separada por vírgulas; padrão `*`), com `allow_credentials=False`, métodos `GET`, `POST`, `OPTIONS` e cabeçalhos `Authorization`, `Content-Type`.

### Variáveis de ambiente

| Variável | Padrão | Descrição |
|---|---|---|
| `RUMO_API_TOKEN` | `""` (desligado) | Token Bearer exigido em `POST /perguntar` e `POST /cardapio/atualizar` |
| `RUMO_CORS_ORIGINS` | `"*"` | Origens CORS permitidas, separadas por vírgula |
| `RUMO_BUSCA` | `hibrido` (se Chroma existir) ou `bm25` | Modo de busca dos agentes (`hibrido`, `denso` ou `bm25`) |
| `RUMO_LLM_BACKEND` | `hf` | Backend de geração (`hf`, `ollama`, `openai` ou `extrativo`) |
| `RUMO_HF_MODEL` | `Qwen/Qwen2.5-7B-Instruct` | Modelo local Hugging Face quando `RUMO_LLM_BACKEND=hf` |
| `RUMO_HF_4BIT` | `1` | Ativa quantização 4 bits (`bitsandbytes`) no backend `hf` |
| `RUMO_OLLAMA_MODEL` | `qwen2.5:7b` | Modelo usado quando `RUMO_LLM_BACKEND=ollama` |
| `OLLAMA_URL` | `http://localhost:11434` | Endereço do servidor Ollama |
| `RUMO_OPENAI_URL` | `https://api.openai.com/v1` | Endpoint compatível com API OpenAI (ex.: OpenRouter) |
| `RUMO_OPENAI_MODEL` | `gpt-4o-mini` | Modelo usado no backend `openai` |
| `RUMO_OPENAI_TIMEOUT` | `180` | Timeout em segundos para chamadas ao backend `openai` |
| `RUMO_EMBEDDING` | `BAAI/bge-m3` | Modelo de embeddings (define o diretório do ChromaDB) |
| `RUMO_USAR_D1` | `1` | Habilita o classificador de consultas compostas (`0` desliga) |
| `RUMO_DECISION_MODEL` | `LiquidAI/d1-omni-600M` | Modelo do Estágio 1 de decisão de decomposição |
| `RUMO_DECISION_THRESHOLD` | `0.39` | Limiar de probabilidade para acionar decomposição |
| `RUMO_DECOMP_MODEL` | valor de `RUMO_OLLAMA_MODEL` | Modelo usado na decomposição de perguntas compostas |
| `RUMO_CARDAPIO_AUTO_FETCH` | `1` | Liga (`1`) ou desliga (`0`) a sincronização automática do cardápio |
| `RUMO_CARDAPIO_INTERVALO_SEGUNDOS` | `3600` | Intervalo (mínimo `60` s) do loop periódico do cardápio |
| `RUMO_CARDAPIO_COOLDOWN_SEGUNDOS` | `3600` | Intervalo mínimo entre tentativas de coleta no site do RU |
| `RUMO_CARDAPIO_TIMEOUT` | `15` | Timeout (segundos) na coleta do cardápio semanal |
| `HF_HUB_OFFLINE` | *(não definida)* | Quando `1`, impede acesso à rede para modelos já em cache local (`RN-04`) |
| `VERCEL` | *(não definida)* | Quando definida, desativa o agendador de cardápio em segundo plano |

<p class="legenda">Tabela 1. Variáveis de ambiente lidas por <code>rag/rumo_rag/api.py</code> e <code>rag/rumo_rag/config.py</code>.</p>

---

## 2. Inventário de rotas ativas

| Método | Rota | Auth | Finalidade |
|---|---|---|---|
| `GET` | `/` | Não | Descoberta do serviço, status e lista de rotas ativas |
| `GET` | `/saude` | Não | Diagnóstico operacional (busca, backend, chunks, agentes e cardápio) |
| `POST` | `/perguntar` | Opcional (`TOKEN`) | Consulta principal multiagente (contrato v1.0 com o Grupo 09) |
| `GET` | `/cardapio` | Não | Consulta determinística ao cardápio estruturado (`F56` + histórico) |
| `POST` | `/cardapio/atualizar` | Opcional (`TOKEN`) | Força sincronização imediata do cardápio da semana corrente |
| `GET` | `/precos` | Não | Tabela oficial de preços do RU por grupo (`I`–`IV`) com procedência (`#66`) |
| `GET` | `/calendario` | Não | Consulta determinística ao calendário acadêmico e vigência (`#57`) |
| `GET` | `/privacidade/documento` | Não | Contrato de privacidade e aviso pré-upload para documentos (`#60`) |
| `POST` | `/privacidade/extrair` | Não | Extração efêmera em RAM de Comprovante de Matrícula SIGAA (`#60`) |
| `POST` | `/minha-semana` | Não | Grade semanal (`seg`–`sáb`), dia sem aula e alertas AI-first (`#59`) |
| `GET` | `/web/*` | Não | Arquivos estáticos do SDK e protótipo web (`rag/web/`, HTML habilitado) |

<p class="legenda">Tabela 2. Rotas HTTP atualmente implementadas em <code>rag/rumo_rag/api.py</code>.</p>

---

## 3. Especificação dos endpoints

### `GET /`

Identificação básica do serviço e descoberta de rotas.

=== "Resposta (`200 OK`)"

    ```json
    {
      "servico": "RUmo · Grupo 04",
      "status": "ok",
      "multiagente": true,
      "rotas": [
        "/saude",
        "/perguntar",
        "/calendario",
        "/precos",
        "/cardapio",
        "/cardapio/atualizar",
        "/privacidade/documento",
        "/privacidade/extrair",
        "/minha-semana",
        "/web"
      ]
    }
    ```

---

### `GET /saude`

Health check oficial (utilizado pelo Render em `render.yaml` e pela tela **Perfil & Privacidade**). Expõe a configuração ativa, o total de chunks no BM25 e o estado de sincronização do cardápio.

=== "Resposta (`200 OK`)"

    ```json
    {
      "status": "ok",
      "grupo": "grupo04",
      "busca": "bm25",
      "backend": "extrativo",
      "token": false,
      "modelo": null,
      "chunks": 2001,
      "multiagente": true,
      "agentes": [
        "Agente RU",
        "Agente Fluxo",
        "Agente Validador",
        "Sintetizador"
      ],
      "cardapio_semanal": true,
      "cardapio": {
        "atualizado": true,
        "semana_local": {
          "inicio": "2026-11-16",
          "fim": "2026-11-22"
        },
        "status": "atualizado_cache",
        "ultima_verificacao_em": null,
        "ultimo_erro": null,
        "ultima_semana_publicada": null
      }
    }
    ```

---

### `POST /perguntar`

Endpoint principal do assistente (**Milton** / `Orquestrador` multiagente), compatível com o contrato v1.0 combinado com o Grupo 09.

- **Autenticação:** `Authorization: Bearer <token>` quando `RUMO_API_TOKEN` estiver definido (`401` se inválido).
- **Query parameter opcional:** `trace=true` (booleano, padrão `false`; equivalente a `trace: true` ou `incluir_trace: true` no corpo JSON).

**Corpo da requisição (`Pergunta`):**

| Campo | Tipo | Obrigatório | Padrão / Limites | Descrição |
|---|---|---|---|---|
| `pergunta` | `string` | Sim | `min_length=1`, `max_length=1000` | Pergunta em linguagem natural |
| `contexto` | `object` | Não | `{}` | Contexto opcional da sessão (chaves extras são ignoradas) |
| `contexto.campus` | `string` | Não | `"gama"` | Campus de referência |
| `contexto.data` | `string` (`YYYY-MM-DD`) | Não | `null` | Data de referência para resolver *"hoje"* e *"amanhã"* com o calendário acadêmico |
| `contexto.curso` | `string` | Não | `null` (`max_length=60`) | Curso de graduação (ex.: `"software"`, `"energia"`, `"automotiva"`) |
| `contexto.curriculo_id` | `string` | Não | `null` (`max_length=60`) | Identificador explícito de currículo no grafo (ex.: `"software-2024-2"`) |
| `contexto.vigencia` | `string` | Não | `null` (`max_length=20`) | Vigência/ano de ingresso (ex.: `"2024/2"`, `"2020"`) |
| `contexto.perfil` | `object` | Não | `null` | Perfil opcional sanitizado por allowlist estrita (`disciplinas`, `turmas`, `aulas`), descartando PII |
| `max_trechos` | `integer` | Não | `5` (`1 <= x <= 8`) | Limite de trechos recuperados por subpergunta |
| `trace` | `boolean` | Não | `false` | Inclui o bloco `trace` detalhado na resposta |
| `incluir_trace` | `boolean` | Não | `false` | Alias de `trace` |

**Regras operacionais:**

1. **Anotação de data (`com_data`):** quando `contexto.data` é informada e a pergunta cita *"hoje"* ou *"amanhã"*, a API consulta `carregar_calendario().consultar_data(d)` e anota dia da semana, data (`dd/mm/aaaa`) e situação letiva. Em perguntas compostas, a anotação é removida antes da decomposição (`#91`).
2. **Fallback automático (`_executar_com_fallback`):** qualquer exceção ou falha de geração em `hf`/`ollama`/`openai` aciona automaticamente a reexecução com `backend="extrativo"`, devolvendo `"backend": "extrativo"` (ver [Monitoramento e erros](monitoramento-e-erros.md#tratamento-basico-de-erros)).
3. **Renumeração global de citações (`#91`):** em respostas multiagente com mais de uma parte, os marcadores `[n]` no texto e na lista `fontes` são renumerados globalmente para garantir unicidade.
4. **Bloqueio LGPD (`#60`):** dados em `contexto.perfil` nunca são enviados a LLMs externos (`openai`/`openrouter`).

=== "Requisição"

    ```json
    {
      "pergunta": "Qual o prato vegano do almoço de hoje e quais os pré-requisitos de Testes de Software?",
      "contexto": {
        "campus": "gama",
        "data": "2026-11-20",
        "curso": "software"
      },
      "max_trechos": 5,
      "trace": false
    }
    ```

=== "Resposta (`200 OK`)"

    ```json
    {
      "grupo": "grupo04",
      "resposta": "[Agente RU] ... [1]\n\n[Agente Fluxo] Pré-requisitos confirmados de Testes de Software (FGA0314)... [2]",
      "encontrou_base": true,
      "fontes": [
        {
          "n": 1,
          "doc_id": "F56",
          "titulo": "Cardápio semanal do RU Gama — 16/11 a 22/11/2026",
          "orgao": "UnB · Diretoria do RU",
          "pagina": 2,
          "coleta": "2026-11-20",
          "url": "https://ru.unb.br/wp-content/uploads/2026/11/Gama-Semana-01-16-11-a-20-11-1.pdf"
        },
        {
          "n": 2,
          "doc_id": "F16",
          "titulo": "Fluxograma de Engenharia de Software (235 créditos) — transcrição",
          "orgao": "UnB · FCTE · Engenharia de Software (transcrição do Grupo 04)",
          "pagina": 1,
          "coleta": "2026-11-06",
          "url": "https://software.unb.br/matriz-curricular/"
        }
      ],
      "valores_sem_fonte": [],
      "backend": "extrativo",
      "tempo_ms": 48
    }
    ```

=== "Bloco `trace` (`?trace=true`)"

    ```json
    {
      "trace": {
        "subperguntas": [
          {"pergunta": "Qual o prato vegano do almoço de hoje?", "eixo": "ru"},
          {"pergunta": "Quais os pré-requisitos de Testes de Software?", "eixo": "fluxo"}
        ],
        "etapas": [],
        "interacoes": [],
        "degradado": false,
        "avisos": []
      }
    }
    ```

=== "Sem base / Recusa (`200 OK`)"

    ```json
    {
      "grupo": "grupo04",
      "resposta": "Não encontrei essa informação nas fontes da base.",
      "encontrou_base": false,
      "fontes": [],
      "valores_sem_fonte": [],
      "backend": "extrativo",
      "tempo_ms": 12
    }
    ```

**Erros:** `401 Unauthorized` (token inválido/ausente) e `422 Unprocessable Entity` (validação Pydantic).

---

### `GET /cardapio`

Consulta determinística ao cardápio estruturado do RU Gama (`ferramentas.cardapio_do_dia`), cobrindo a semana corrente e o histórico salvo em `rag/dados/cardapios/` (sem acionar a RAG).

| Query param | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `data` | `string` | Não | Data (`YYYY-MM-DD`, `dd/mm/aaaa` ou dia da semana; padrão: hoje) |
| `refeicao` | `string` | Não | `cafe`, `almoco` ou `jantar` (omitido retorna todas as refeições do dia) |

=== "Resposta (`200 OK` — `ResultadoFerramenta`)"

    ```json
    {
      "ferramenta": "cardapio_do_dia",
      "argumentos": {"data": "2026-11-20", "refeicao": "almoco"},
      "dono": "Agente RU",
      "sucesso": true,
      "recusado": false,
      "motivo_recusa": null,
      "dados": {
        "semana": {"inicio": "2026-11-16", "fim": "2026-11-22"},
        "refeicoes": []
      },
      "fontes": [],
      "trechos_evidencia": [],
      "texto_base": "...",
      "alertas": []
    }
    ```

Quando não existe cardápio para a data consultada, retorna `HTTP 200` com `"sucesso": false` e `"recusado": true`.

---

### `POST /cardapio/atualizar`

Dispara manualmente a sincronização do cardápio semanal no site oficial do RU (`forcar=True`), ignorando o cooldown automático.

- **Autenticação:** exige `Authorization: Bearer <token>` quando `RUMO_API_TOKEN` está ativo (`401` caso contrário).

=== "Resposta (`200 OK`)"

    ```json
    {
      "atualizado": true,
      "status": "atualizado",
      "semana": {"inicio": "2026-11-16", "fim": "2026-11-22"},
      "refeicoes_total": 21,
      "motivo": null,
      "estado": {
        "atualizado": true,
        "semana_local": {"inicio": "2026-11-16", "fim": "2026-11-22"},
        "status": "atualizado",
        "ultima_verificacao_em": "2026-12-02T16:20:00",
        "ultimo_erro": null,
        "ultima_semana_publicada": {"inicio": "2026-11-16", "fim": "2026-11-22"}
      }
    }
    ```

---

### `GET /precos`

Retorna a tabela oficial de preços do RU por grupo de subsídio (`I`, `II`, `III`, `IV`), extraída da fonte `F04`, para que o navegador selecione o valor localmente sem enviar o perfil do estudante ao servidor (`RNF06` / `#66`).

=== "Resposta (`200 OK`)"

    ```json
    {
      "grupos": {
        "I": {
          "cafe": {
            "valor": 0.0,
            "fonte": {
              "doc_id": "F04",
              "pagina": 1,
              "chunk_id": "F04-0001",
              "titulo": "Valores das refeições e grupos de acesso",
              "url": "https://ru.unb.br/precos-e-grupos/"
            }
          },
          "almoco": {"valor": 0.0, "fonte": {"doc_id": "F04", "...": "..."}},
          "jantar": {"valor": 0.0, "fonte": {"doc_id": "F04", "...": "..."}}
        },
        "II": {"cafe": {"valor": 3.9, "fonte": {"...": "..."}}, "almoco": {"valor": 5.2, "fonte": {"...": "..."}}, "jantar": {"valor": 5.2, "fonte": {"...": "..."}}},
        "III": {"...": "..."},
        "IV": {"...": "..."}
      },
      "avisos": []
    }
    ```

---

### `GET /calendario`

Consulta determinística ao calendário acadêmico estruturado da UnB (`#57`).

- **Query parameter opcional:** `data` (`YYYY-MM-DD`).
- **Sem `data`:** retorna visão geral (`versao`, `semestres`, `documentos_calendario`, `vigencia_referencia`).
- **Com `data`:** retorna a classificação do dia (`status`: `dia_letivo`, `feriado`, `ponto_facultativo`, `domingo`, `fora_periodo_aulas` ou `sem_calendario_vigente`), `tem_aula`, `bloqueia_agenda`, `feriado`, `ponto_facultativo`, `eventos`, `fontes`, `auditoria_vigencia` e `resumo`.

=== "Com `data` (`GET /calendario?data=2026-11-20`)"

    ```json
    {
      "data": "2026-11-20",
      "data_br": "20/11/2026",
      "dia_semana": "sexta-feira",
      "vigente": true,
      "status": "feriado",
      "tem_aula": false,
      "bloqueia_agenda": true,
      "semestre": "2026.2",
      "feriado": {
        "data": "2026-11-20",
        "dia_semana": "sexta-feira",
        "nome": "Dia Nacional de Zumbi e da Consciência Negra",
        "abrangencia": "nacional"
      },
      "ponto_facultativo": null,
      "eventos": [],
      "fontes": [],
      "auditoria_vigencia": {},
      "resumo": "Não há aula nem expediente acadêmico em 20/11/2026 (sexta-feira): ..."
    }
    ```

---

### `GET /privacidade/documento`

Retorna o contrato oficial de privacidade e o texto do aviso obrigatório exibido **antes** do seletor de upload de PDF pessoal (`#60` / LGPD).

=== "Resposta (`200 OK`)"

    ```json
    {
      "versao": "1.0",
      "epico": "#59",
      "aviso_antes_upload": "Antes de selecionar o arquivo: envie preferencialmente o Comprovante ou Atestado de Matrícula do SIGAA...",
      "campos_permitidos": ["codigo", "turma", "horario", "sala"],
      "campos_descartados": ["aluno", "arquivo", "cpf", "email", "endereco", "estudante", "historico", "ira", "matricula", "mencao", "mencoes", "mp", "nome", "nome_completo", "notas", "pdf", "registro_academico", "reprovacoes", "rg", "telefone", "texto_bruto"],
      "documentos_aceitos": [
        "comprovante_solicitacao_matricula",
        "comprovante_matricula",
        "atestado_matricula"
      ],
      "documentos_recusados": ["historico_escolar"],
      "mensagem_recusa_historico": "Histórico escolar não é aceito nesta etapa...",
      "processamento_preferencial": "navegador",
      "fallback_servidor": "memoria_efemera_sem_disco",
      "armazenamento_servidor": false,
      "armazenamento_perfil": "navegador_localStorage",
      "envio_llm_externo": false,
      "tamanho_maximo_bytes": 5242880
    }
    ```

---

### `POST /privacidade/extrair`

Fallback efêmero em memória RAM para extrair exclusivamente os 4 campos operacionais (`codigo`, `turma`, `horario`, `sala`) de um PDF de **Comprovante/Atestado de Matrícula do SIGAA** (`#60`).

- **Corpo da requisição:** bytes brutos do PDF (`Content-Type: application/pdf` ou `application/octet-stream`), lidos em streaming até o limite de **5 MB** (`5.242.880` bytes).
- **Garantias:** nenhum arquivo é gravado em disco ou banco; `buffer.clear()` executa em bloco `finally`; **Histórico Escolar é recusado**.

=== "Sucesso (`200 OK`)"

    ```json
    {
      "sucesso": true,
      "recusado": false,
      "tipo_documento": "comprovante_solicitacao_matricula",
      "disciplinas": [
        {"codigo": "FGA0314", "turma": "01", "horario": "24M34", "sala": "I9"}
      ],
      "campos_mantidos": ["codigo", "turma", "horario", "sala"],
      "persistido_em_servidor": false,
      "enviado_llm_externo": false
    }
    ```

=== "Recusa controlada (`200 OK`)"

    Motivos em `motivo`: `historico_escolar_nao_suportado`, `sem_disciplinas_validas` ou `pdf_invalido` (arquivo > 5 MB ou PDF corrompido).

    ```json
    {
      "sucesso": false,
      "recusado": true,
      "tipo_documento": "historico_escolar",
      "motivo": "historico_escolar_nao_suportado",
      "mensagem": "Histórico escolar não é aceito nesta etapa...",
      "disciplinas": [],
      "campos_mantidos": ["codigo", "turma", "horario", "sala"],
      "persistido_em_servidor": false,
      "enviado_llm_externo": false
    }
    ```

=== "Leitor PDF indisponível (`503 Service Unavailable`)"

    Retornado quando `pypdf` não está instalado no ambiente do servidor:

    ```json
    {
      "sucesso": false,
      "recusado": true,
      "motivo": "leitor_pdf_indisponivel",
      "mensagem": "Leitor de PDF indisponível neste servidor; use o processamento no navegador.",
      "tipo_documento": "desconhecido",
      "disciplinas": [],
      "campos_mantidos": ["codigo", "turma", "horario", "sala"],
      "persistido_em_servidor": false,
      "enviado_llm_externo": false
    }
    ```

---

### `POST /minha-semana`

Monta a grade semanal de **segunda-feira a sábado** a partir do perfil sanitizado do estudante, hidratando turmas faltantes com a oferta pública do SIGAA (`F59`), cruzando com o calendário acadêmico (`#57`) e os horários do RU Campus Gama (`F03`), e gerando alertas proativos (`intervalos_apertados`, `janelas_ru`, `saida_recomendada`, `dia_sem_aula`) sem persistência nem envio a LLM externo (`#59`).

**Corpo da requisição (`EntradaMinhaSemana`):**

| Campo | Tipo | Padrão / Limites | Descrição |
|---|---|---|---|
| `perfil` | `object` | `{}` | Aceita `disciplinas` (`codigo`, `turma`, `horario`, `sala`), `turmas` (`"FGA0314-01"` ou `{codigo, turma}`) e/ou `aulas` (`dia`, `horario`, `codigo`, `turma`, `disciplina`, `sala`) |
| `data` | `string` (`YYYY-MM-DD`) | `null` | Data de referência para cruzamento com o calendário acadêmico |
| `origem` | `string` | `"portaria"` (`max_length=60`) | Origem de deslocamento para o contrato de rotas do Grupo 09 |
| `margem_seguranca_min` | `integer` | `4` (`0 <= x <= 60`) | Margem conservadora em minutos para cálculo de saída |

=== "Requisição"

    ```json
    {
      "perfil": {
        "disciplinas": [
          {"codigo": "FGA0314", "turma": "01", "horario": "24M34", "sala": "I9"}
        ]
      },
      "data": "2026-11-23",
      "origem": "portaria",
      "margem_seguranca_min": 4
    }
    ```

=== "Resposta (`200 OK`)"

    ```json
    {
      "tem_perfil": true,
      "hidratado_sigaa": false,
      "data_referencia": "2026-11-23",
      "semana": {"inicio": "2026-11-23", "fim": "2026-11-28"},
      "dias": [
        {
          "dia": "segunda-feira",
          "data": "2026-11-23",
          "data_br": "23/11/2026",
          "tem_aula": true,
          "dia_sem_aula": false,
          "mensagem_dia_sem_aula": null,
          "aulas": [],
          "insights": [],
          "saida_recomendada": null,
          "intervalos_apertados": [],
          "janelas_ru": [],
          "calendario": {}
        }
      ],
      "avisos": [],
      "contrato_mapa": {
        "origem_padrao": "portaria",
        "margem_seguranca_min_padrao": 4,
        "resolvedor_sala_conectado": false,
        "motor_rotas_conectado": false
      },
      "fonte_ru": {"doc_id": "F03", "...": "..."},
      "persistido_em_servidor": false,
      "enviado_llm_externo": false
    }
    ```

---

### `GET /web/*`

Montagem estática (`StaticFiles(directory=rag/web, html=True)`) servida automaticamente pela API quando `rag/web/` existe:

- `/web/demo-perfil.html` — protótipo técnico de perfil local, upload efêmero SIGAA e *Minha Semana*;
- `/web/rumo-perfil.js` — SDK JavaScript de perfil em `localStorage` (`#66`).

---

## 4. Extensões planejadas na Entrega 6 (Template — ainda não expostas)

!!! info "Rotas planejadas para a interface unificada"
    Conforme especificado em [Arquitetura e stack (seção 3.5)](arquitetura-e-stack.md#fluxo-de-navegacao-e-experiencia-do-usuario-template), as extensões abaixo estão previstas para sustentar integralmente as 5 abas do app *mobile-first* e serão documentadas aqui à medida que forem implementadas:

| Extensão planejada | Objetivo | Status |
|---|---|---|
| `GET /grafo` *(e cálculo stateless de progresso)* | Expor cursos, currículos, nós, arestas (`OU`/tracejadas), gargalos e matérias liberadas para a aba **Fluxograma** | `[A implementar]` |
| `GET /turmas` | Consulta filtrável da oferta `fcte_2026-2.json` (`codigo`, `dia`, `busca`) para o *bottom-sheet* de disciplinas e seletor de turmas | `[A implementar]` |
| Revisão controlada da `#60` (Histórico Escolar efêmero) | Extrair em RAM somente `{aprovadas, cursando}` (descartando notas, menções, IRA, reprovações e PII) sem envio a LLM externo | `[A implementar]` |
| Middleware de logs JSON sem PII | Registrar `request_id`, `method`, `path`, `status_code`, `latencia_ms` e `backend_efetivo` em `stdout` (ver [Monitoramento e erros](monitoramento-e-erros.md)) | `[A implementar]` |

<p class="legenda">Tabela 3. Extensões planejadas do back-end para o fechamento da Entrega 6.</p>

---

??? abstract "Histórico de revisão"

    | Data | Versão | Descrição | Autor |
    | :---: | :---: | --- | --- |
    | 02/12/2026 | 1.0 | Referência completa da API HTTP atual (`rag/rumo_rag/api.py`), variáveis de ambiente, contratos de requisição/resposta e mapeamento das extensões planejadas da Entrega 6 | Grupo 04 |
