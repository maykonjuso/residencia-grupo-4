# Documentação da API do Backend

Referência técnica completa da API HTTP do **RUmo** (`rag/rumo_rag/api.py`, FastAPI `v1.0.0`), utilizada tanto pelo módulo web local (`/web`) quanto pela integração com o portal do [Grupo 09](../visao/escopo-grupos.md) (*FcteMapping*) e clientes externos.

!!! tip "Documentação interativa (OpenAPI)"
    Com o servidor rodando localmente, o FastAPI expõe automaticamente o Swagger UI em `http://localhost:8002/docs` e o ReDoc em `http://localhost:8002/redoc`.

---

## 1. Como executar

```bash
cd rag
uvicorn rumo_rag.api:app --host 0.0.0.0 --port 8002
```

Para executar em modo leve (sem GPU, sem ChromaDB e sem servidor de LLM externo — mesmo modo usado no fallback automático da API):

```bash
cd rag
RUMO_BUSCA=bm25 RUMO_LLM_BACKEND=extrativo uvicorn rumo_rag.api:app --port 8002
```

### Ciclo de vida (`lifespan`)

Na inicialização da aplicação, se `RUMO_CARDAPIO_AUTO_FETCH` estiver ativo (padrão `1`) e a variável `VERCEL` não estiver definida, o backend inicia uma tarefa assíncrona em segundo plano (`_loop_sincronizacao_cardapio`) que verifica periodicamente a semana corrente do cardápio do RU Gama via `cardapio.sincronizar_semana_atual()` sem bloquear as requisições HTTP.

---

## 2. Autenticação e CORS

### Autenticação (`Bearer Token`)

- Controlada pela variável de ambiente `RUMO_API_TOKEN`.
- **Quando vazia (padrão local):** todas as rotas aceitam requisições sem cabeçalho `Authorization`.
- **Quando definida:** as rotas protegidas (`POST /perguntar` e `POST /cardapio/atualizar`) exigem:

```http
Authorization: Bearer <RUMO_API_TOKEN>
```

A verificação usa comparação em tempo constante (`secrets.compare_digest`). Em caso de ausência ou divergência, a API retorna **HTTP `401 Unauthorized`** com `WWW-Authenticate: Bearer`:

```json
{
  "detail": "Token ausente ou inválido."
}
```

### CORS

- Origens permitidas configuráveis por `RUMO_CORS_ORIGINS` (lista separada por vírgulas; padrão `*`).
- `allow_credentials`: `false`
- `allow_methods`: `GET`, `POST`, `OPTIONS`
- `allow_headers`: `Authorization`, `Content-Type`

---

## 3. Variáveis de ambiente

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
| `RUMO_CARDAPIO_INTERVALO_SEGUNDOS` | `3600` | Intervalo (mínimo `60` s) do loop de verificação do cardápio |
| `RUMO_CARDAPIO_COOLDOWN_SEGUNDOS` | `3600` | Intervalo mínimo entre tentativas de download no site do RU |
| `RUMO_CARDAPIO_TIMEOUT` | `15` | Timeout (segundos) na coleta do cardápio semanal |
| `HF_HUB_OFFLINE` | *(não definida)* | Quando `1`, impede acesso à rede para modelos já em cache local (RN-04) |
| `VERCEL` | *(não definida)* | Quando definida, desativa o agendador de cardápio em segundo plano |

<p class="legenda">Tabela 1. Variáveis de ambiente lidas por <code>rag/rumo_rag/api.py</code> e <code>rag/rumo_rag/config.py</code>.</p>

---

## 4. Resumo das rotas

| Método | Rota | Auth | Finalidade |
|---|---|---|---|
| `GET` | `/` | Não | Identificação do serviço, status e lista de rotas |
| `GET` | `/saude` | Não | Diagnóstico de busca, backend LLM, chunks, agentes e cardápio |
| `POST` | `/perguntar` | Opcional (`TOKEN`) | Consulta principal multiagente (contrato v1.0 com o Grupo 09) |
| `GET` | `/cardapio` | Não | Consulta determinística ao cardápio semanal estruturado (`#54`) |
| `POST` | `/cardapio/atualizar` | Opcional (`TOKEN`) | Força sincronização imediata do cardápio da semana atual |
| `GET` | `/precos` | Não | Tabela de preços do RU por grupo (I a IV) com procedência (`#66`) |
| `GET` | `/calendario` | Não | Consulta determinística ao calendário acadêmico e vigência (`#57`) |
| `GET` | `/privacidade/documento` | Não | Contrato de privacidade e aviso pré-upload para documentos (`#59`) |
| `POST` | `/privacidade/extrair` | Não | Extração efêmera em RAM de Comprovante de Matrícula SIGAA (`#59`) |
| `POST` | `/minha-semana` | Não | Grade semanal, alertas proativos e cruzamento com RU/calendário (`#59`) |
| `GET` | `/web/*` | Não | Arquivos estáticos do front-end local (`rag/web/`, HTML habilitado) |

<p class="legenda">Tabela 2. Inventário de rotas expostas pelo FastAPI em <code>rag/rumo_rag/api.py</code>.</p>

---

## 5. Referência detalhada dos endpoints

### `GET /`

Retorna a identificação do serviço e a lista das rotas ativas.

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

Retorna o estado operacional do backend, incluindo contagem de chunks indexados no BM25, configuração de busca/LLM, lista dos agentes ativos e status da sincronização do cardápio semanal.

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

| Campo | Tipo | Descrição |
|---|---|---|
| `modelo` | `string \| null` | Nome do modelo configurado para `hf`, `ollama` ou `openai`; `null` em modo `extrativo` |
| `token` | `boolean` | Indica se `RUMO_API_TOKEN` está ativo |
| `cardapio_semanal` | `boolean` | `true` se o arquivo de cardápio da semana vigente está disponível |
| `cardapio` | `object` | Snapshot de `cardapio.estado_sincronizacao()` |

---

### `POST /perguntar`

Rota principal de perguntas em linguagem natural. Executa o `Orquestrador` multiagente (`Agente RU`, `Agente Fluxo`, `Agente Validador` e `Sintetizador`) respeitando o contrato v1.0 combinado com o Grupo 09.

**Parâmetros:**

- **Cabeçalho opcional/obrigatório:** `Authorization: Bearer <token>` (quando `RUMO_API_TOKEN` estiver definido).
- **Query parameter opcional:** `trace=true` (booleano, padrão `false`; equivale a enviar `"trace": true` ou `"incluir_trace": true` no JSON).

**Corpo da requisição (`Pergunta`):**

| Campo | Tipo | Obrigatório | Padrão / Restrições | Descrição |
|---|---|---|---|---|
| `pergunta` | `string` | Sim | `min_length=1`, `max_length=1000` | Pergunta do estudante em linguagem natural |
| `contexto` | `object` | Não | `{}` | Contexto opcional da sessão (campos desconhecidos são ignorados) |
| `contexto.campus` | `string` | Não | `"gama"` | Campus de referência |
| `contexto.data` | `string` (`YYYY-MM-DD`) | Não | `null` | Data de referência para resolver *"hoje"* e *"amanhã"* contra o calendário acadêmico |
| `contexto.curso` | `string` | Não | `null` (`max_length=60`) | Curso de graduação (ex.: `"software"`, `"energia"`, `"automotiva"`) |
| `contexto.curriculo_id` | `string` | Não | `null` (`max_length=60`) | Identificador explícito de currículo no grafo (ex.: `"software-2024-2"`) |
| `contexto.vigencia` | `string` | Não | `null` (`max_length=20`) | Vigência/ano de ingresso (ex.: `"2024/2"`, `"2020"`) |
| `contexto.perfil` | `object` | Não | `null` | Perfil opcional do estudante; passa por allowlist estrita (`disciplinas`, `turmas`, `aulas`) descartando qualquer PII |
| `max_trechos` | `integer` | Não | `5` (`1 <= max_trechos <= 8`) | Quantidade máxima de trechos recuperados por subpergunta |
| `trace` | `boolean` | Não | `false` | Inclui o bloco `trace` detalhado na resposta |
| `incluir_trace` | `boolean` | Não | `false` | Alias de `trace` |

**Comportamentos importantes:**

1. **Resolução de data (`com_data`):** se `contexto.data` for informada e a pergunta contiver *"hoje"* ou *"amanhã"*, a API consulta o calendário acadêmico vigente e anota dia da semana, data (`dd/mm/aaaa`) e situação letiva (dia letivo, feriado, ponto facultativo, domingo ou fora do período de aulas). Em perguntas compostas, a anotação é removida antes da decomposição para não gerar subpergunta espúria (`#91`).
2. **Fallback automático:** se a execução com backend generativo (`hf`, `ollama`, `openai`) lançar exceção ou falhar em alguma parte, a API refaz a execução automaticamente em modo `extrativo` e informa `"backend": "extrativo"` na resposta.
3. **Renumeração global de citações:** em respostas multiagente com várias partes, todas as citações `[n]` no texto e na lista `fontes` são renumeradas globalmente para que cada `n` seja único (`#91`).
4. **Privacidade em `contexto.perfil`:** `privacidade.sanitizar_perfil_contexto()` remove qualquer dado pessoal (CPF, matrícula, nome, e-mail, notas) antes do roteamento, e perguntas que dependam de dados pessoais são bloqueadas para backends LLM externos.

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

=== "Bloco `trace` (quando `trace=true`)"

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

=== "Recusa / Sem base (`200 OK`)"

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

**Códigos de erro:** `401` (token inválido/ausente quando `RUMO_API_TOKEN` está ativo) e `422` (payload inválido segundo Pydantic, ex.: `pergunta` vazia ou `max_trechos` fora de `1..8`).

---

### `GET /cardapio`

Consulta determinística ao cardápio semanal estruturado do RU Gama (sem passar pela RAG), retornando os compartimentos, opções, alergênicos identificados e procedência oficial.

**Query parameters opcionais:**

| Parâmetro | Tipo | Descrição |
|---|---|---|
| `data` | `string` | Data no formato `YYYY-MM-DD`, `dd/mm/aaaa` ou nome do dia da semana (padrão: data atual) |
| `refeicao` | `string` | `cafe`, `almoco` ou `jantar` (quando omitido, retorna todas as refeições do dia) |

=== "Exemplo"

    ```bash
    curl "http://localhost:8002/cardapio?data=2026-11-20&refeicao=almoco"
    ```

=== "Estrutura da resposta (`200 OK`)"

    Retorna o dicionário de `ResultadoFerramenta.para_dict()`:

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

Quando não há cardápio cadastrado para a data solicitada, retorna `200 OK` com `"sucesso": false`, `"recusado": true` e `"texto_base": "Não encontrei essa informação nas fontes da base."`.

---

### `POST /cardapio/atualizar`

Dispara manualmente a sincronização do cardápio da semana corrente no site oficial do RU (`forcar=True`), ignorando o cooldown automático.

- **Autenticação:** exige `Authorization: Bearer <token>` quando `RUMO_API_TOKEN` está configurado (`401` caso contrário).

=== "Resposta (`200 OK`)"

    ```json
    {
      "atualizado": true,
      "status": "atualizado",
      "semana": {
        "inicio": "2026-11-16",
        "fim": "2026-11-22"
      },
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

Devolve a tabela completa de preços das refeições do RU por grupo de subsídio (`I`, `II`, `III`, `IV`), extraída da fonte `F04`. O cliente escolhe o valor correspondente ao grupo do estudante localmente no navegador sem enviar o perfil ao servidor (RNF06, `#66`).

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

Consulta determinística do calendário acadêmico estruturado da UnB (`#57`).

**Query parameter opcional:** `data` (`YYYY-MM-DD`).

- **Sem `data`:** retorna a visão geral dos semestres cadastrados, os documentos de calendário do catálogo e a auditoria de vigência na data atual.
- **Com `data`:** retorna a classificação da data específica (`status`: `dia_letivo`, `feriado`, `ponto_facultativo`, `domingo`, `fora_periodo_aulas` ou `sem_calendario_vigente`), `tem_aula`, `bloqueia_agenda`, eventos, fontes e resumo textual.

=== "Sem `data` (`GET /calendario`)"

    ```json
    {
      "versao": "1.0",
      "semestres": [],
      "documentos_calendario": [],
      "vigencia_referencia": {
        "data": "2026-12-02",
        "vigente": true
      }
    }
    ```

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

Expõe o contrato oficial de privacidade e o texto de aviso obrigatório exibido antes do seletor de upload de documento pessoal (LGPD / Épico `#59`).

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

Fallback efêmero em memória RAM para extração de turmas de um PDF de **Comprovante/Atestado de Matrícula do SIGAA** (`#59`).

- **Corpo da requisição:** bytes brutos do PDF (`Content-Type: application/pdf` ou `application/octet-stream`), lidos em streaming até o limite de **5 MB** (`5.242.880` bytes).
- **Garantias:** nenhum arquivo é gravado em disco ou banco; o buffer é limpo em bloco `finally` (`buffer.clear()`); apenas os 4 campos `codigo`, `turma`, `horario` e `sala` são retornados; **Histórico Escolar é recusado**.

=== "Sucesso (`200 OK`)"

    ```json
    {
      "sucesso": true,
      "recusado": false,
      "tipo_documento": "comprovante_solicitacao_matricula",
      "disciplinas": [
        {
          "codigo": "FGA0314",
          "turma": "01",
          "horario": "24M34",
          "sala": "I9"
        }
      ],
      "campos_mantidos": ["codigo", "turma", "horario", "sala"],
      "persistido_em_servidor": false,
      "enviado_llm_externo": false
    }
    ```

=== "Recusa (`200 OK`)"

    Motivos possíveis em `motivo`: `historico_escolar_nao_suportado`, `sem_disciplinas_validas` ou `pdf_invalido` (ex.: arquivo maior que 5 MB ou PDF corrompido).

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

Monta a grade semanal de **segunda-feira a sábado** a partir do perfil sanitizado do estudante, hidratando turmas faltantes com a oferta pública do SIGAA (`F59`), cruzando com o calendário acadêmico (`#57`) e os horários oficiais do RU Campus Gama (`F03`), e gerando alertas proativos (`intervalos_apertados`, `janelas_ru`, `saida_recomendada` e dias sem aula) sem persistência nem envio a LLM externo (`#59`).

**Corpo da requisição (`EntradaMinhaSemana`):**

| Campo | Tipo | Padrão / Restrições | Descrição |
|---|---|---|---|
| `perfil` | `object` | `{}` | Aceita `disciplinas` (`codigo`, `turma`, `horario`, `sala`), `turmas` (ex.: `["FGA0314-01"]` ou objetos `{codigo, turma}`) e/ou `aulas` (`dia`, `horario`, `codigo`, `turma`, `disciplina`, `sala`) |
| `data` | `string` (`YYYY-MM-DD`) | `null` | Data de referência para vincular a semana ao calendário acadêmico |
| `origem` | `string` | `"portaria"` (`max_length=60`) | Ponto de origem no campus para o contrato de rotas do Grupo 09 |
| `margem_seguranca_min` | `integer` | `4` (`0 <= x <= 60`) | Margem conservadora em minutos para cálculo de saída recomendada |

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
      "semana": {
        "inicio": "2026-11-23",
        "fim": "2026-11-28"
      },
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

Montagem estática (`StaticFiles(directory=rag/web, html=True)`) servida automaticamente quando o diretório `rag/web/` existe:

- `/web/demo-perfil.html` — página interativa de demonstração do perfil local, importação efêmera de comprovante SIGAA e *Minha Semana*
- `/web/rumo-perfil.js` — módulo JavaScript de perfil no navegador (`localStorage`) e consulta a `/precos` e `/minha-semana`

---

## 6. Garantias de conformidade (RN-01 a RN-05 e LGPD)

- **Procedência obrigatória (RN-01 / RN-02):** toda fonte retornada por `/perguntar` traz `n`, `doc_id`, `titulo`, `orgao`, `pagina`, `coleta` e `url`, e `valores_sem_fonte` expõe qualquer divergência sinalizada pelo validador factual.
- **Recusa segura (RN-03):** consultas fora da base devolvem `"encontrou_base": false`, `"fontes": []` e a mensagem padrão `"Não encontrei essa informação nas fontes da base."`.
- **Execução local e controle de rede (RN-04):** o modo `bm25` + `extrativo` (ou LLM local + `HF_HUB_OFFLINE=1`) opera sem chamadas a APIs generativas externas.
- **Privacidade por projeto (RN-05 / LGPD):** `/privacidade/extrair`, `/minha-semana` e `contexto.perfil` em `/perguntar` aplicam allowlist estrita de 4 campos operacionais, nunca gravam dados pessoais em disco ou banco e bloqueiam o envio de dados do perfil para LLMs externos.

---

??? abstract "Histórico de revisão"

    | Data | Versão | Descrição | Autor |
    | :---: | :---: | --- | --- |
    | 02/12/2026 | 1.0 | Documentação completa dos endpoints, schemas, autenticação, variáveis de ambiente e garantias da API HTTP atual (`rag/rumo_rag/api.py`) | Grupo 04 |
