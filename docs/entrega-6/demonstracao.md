# Demonstração end-to-end

Esta página reúne o roteiro da **jornada completa do usuário** — desde a entrada de uma solicitação na interface até a resposta final verificada e ações derivadas — e a matriz de **evidências da integração** entre todos os componentes desenvolvidos nas Entregas 1 a 5.

!!! success "Ambiente validado em produção (07/12/2026)"
    Todas as etapas abaixo foram executadas sobre a aplicação ponta a ponta (**FcteMapping** integrado à API do RUmo em `https://rumo-api-fcte.chilecentral.cloudapp.azure.com`, com `RUMO_API_TOKEN` ativo, busca híbrida `BAAI/bge-m3` + `BM25`, classificador `LiquidAI/d1-omni-600M` e geração via Groq `openai/gpt-oss-20b`), com `22/22` verificações aprovadas em `scripts/smoke_test_producao.py` e `415` testes automatizados offline aprovados.

---

## 1. Resumo da demonstração ponta a ponta

- **API em produção:** `https://rumo-api-fcte.chilecentral.cloudapp.azure.com` (`GET /saude` → `HTTP 200`, `2.001` chunks, `busca: "hibrido"`, `d1-omni` carregado).
- **Front-end integrado:** portal **FcteMapping** ([Muniz2811/FcteMapping#6](https://github.com/Muniz2811/FcteMapping/pull/6) mergeado), operando via ponte server-to-server (`backend/rumo.py` + `backend/consultas_rag.py`) com `Authorization: Bearer <RUMO_API_TOKEN>` mantido no servidor.
- **Data da validação:** `07/12/2026`.

---

## 2. Jornada completa do usuário (evidências reais)

### Etapa 1 — Abertura pulável, Perfil local, Personas e Cartão Proativo

- **Objetivo:** demonstrar o acesso imediato sem login (`RN-05`), o salvamento local do perfil (`localStorage`), a troca rápida entre as 3 personas de demonstração (`#125`) e o cartão proativo determinístico (`POST /proativo`).
- **Execução verificada:**
  - Abertura (`telas/Abertura.tsx`) oferece *"Pular e ir pro mapa"* sem bloquear nenhuma aba; em `Perfil → Demonstração`, o status real de `GET /saude` é exibido e *Apagar tudo* limpa integralmente o `localStorage`.
  - `POST /proativo` em produção respondeu `HTTP 200` em `309 ms`, entregando o cartão contextual com procedência oficial e dispensa por dia (`"Agora não"`).

### Etapa 2 — Consulta ao Restaurante Universitário (preços oficiais + cardápio com alergênicos)

- **Objetivo:** demonstrar a recuperação completa dos 4 grupos de preço oficiais (`F04`), a integração do cardápio semanal oficial do RU Gama (`F99` / `GET /cardapio`) com leitura visual de alergênicos (`#55`) e o Monta-Prato na aba **RU**.
- **Entrada enviada via `POST /api/chat` (FcteMapping → RUmo):** `"Quanto custa o RU?"`
- **Resposta real obtida em produção (`1.436 ms`, `backend: "openai"`, `aprovado: true`, `degradado: false`):**
  ```text
  O custo das refeições no RU varia conforme o grupo de acesso:

  - Grupo I: todas as refeições são gratuitas. [1]
  - Grupo II: café-da-manhã R$ 2,00; almoço e jantar R$ 4,50. [2]
  - Grupo III: café-da-manhã R$ 7,05; almoço e jantar R$ 15,20. [3]
  - Grupo IV: café-da-manhã R$ 1,50; almoço e jantar R$ 2,50. [4]

  Fonte [1–4]: F04 — Valores das refeições e grupos de acesso (UnB · Diretoria do RU, p. 1)
  ```
- **Cardápio e preços determinísticos:** `GET /cardapio` (`200`, `248 ms`) e `GET /precos` (`200`, `265 ms`) alimentam a bandeja *Monta-Prato* no FcteMapping com selos de alergênicos e cálculo local do valor do grupo sem enviar dados pessoais à API.

### Etapa 3 — Privacidade LGPD (`#60`), Minha Semana (`#59`) e Fluxograma + Oferta 2026.2 (`#56` / `#134`)

- **Objetivo:** comprovar transparência LGPD pré-upload (`GET /privacidade/documento`), leitura efêmera de Comprovante de Matrícula, alertas semanais (janelas do RU e feriados `#57`) e navegação pelo Fluxograma com oferta real `2026.2`.
- **Saídas verificadas em produção:**
  - `GET /privacidade/documento` → `HTTP 200` (`337 ms`) com cabeçalho `Cache-Control: no-store`.
  - `GET /grafo` → `HTTP 200` (`540 ms`) expondo os 5 cursos / 8 currículos da FCTE (`POST /grafo/progresso` recalcula cursadas, liberadas `OU` e *O que destrava*).
  - `GET /turmas?limite=3` → `HTTP 200` (`277 ms`) retornando turmas reais de `fcte_2026-2.json` com horários e salas ligadas ao mapa 3D do FcteMapping.
  - `GET /calendario` → `HTTP 200` (`362 ms`) alimentando os alertas de feriado na aba **Grade** (`POST /minha-semana`), incluindo estado explícito de dia sem aula.

### Etapa 4 — Consulta composta multiagente (Decomposição `d1-omni` + RAG + Ferramenta + Validador)

- **Objetivo:** demonstrar uma pergunta composta passando pelo `FcteMapping` (`backend/assistente.py` → `backend/consultas_rag.py`) até o `Orquestrador` em produção: classificação/decomposição real pelo `LiquidAI/d1-omni-600M`, execução paralela de subconsultas, validação factual ativa (`Agente Validador`) e resposta unificada com citações `[1]` e `[2]`.
- **Entrada enviada via `POST /api/chat` (FcteMapping → RUmo):** `"Qual o preço do almoço no RU para estudante do grupo I e o que tem no almoço de hoje?"`
- **Resposta e trace reais obtidos em produção (`1.862 ms`, `backend: "openai"`, `degradado: false`):**
  ```text
  [Agente RU] Qual é o preço do almoço no RU para estudante do grupo I?
  Almoço gratuito. [1]

  [Agente RU] O que tem no almoço de hoje no RU?
  Almoço de hoje (segunda-feira, 07/12/2026) no RU Gama:
  - Salada: Alface roxa; Caponata de berinjela [Alergênicos: cogumelo] [2]
  - Prato principal: Carne ao molho de vinho (padrão) [soja]; Risoto com espinafre,
    ricota e castanha (ovolacto) [oleaginosa, leite]; Soja refogada com legumes (vegano) [soja] [2]
  - Guarnição: Abóbora assada | Arroz branco/integral | Feijão carioca | Laranja | Guaraná [2]

  Fontes:
  [1] F04 — Valores das refeições e grupos de acesso (UnB · Diretoria do RU)
  [2] F99 — Cardápio semanal do RU Gama — Almoço · segunda-feira 07/12/2026 (PDF oficial)

  Trace:
  - subperguntas: 2 (decompostas pelo LiquidAI/d1-omni-600M)
  - execucoes: [Agente RU (RAG, 0.70s), Agente RU (cardapio_do_dia, 0.77s)]
  - validacao: [{agente: "ru", aprovado: true}, {agente: "ru", aprovado: true}]
  ```
- **Consulta curricular (`Agente Fluxo`):** `POST /perguntar` sobre `FGA0314` respondeu `HTTP 200` (`701 ms` na VM) usando `grafo_fluxo` com validação aprovada.

### Etapa 5 — Tratamento de erro, segurança OWASP e recusa segura (`RN-03` e `#60`)

- **Objetivo:** comprovar estabilidade, controle de acesso e honestidade diante de entradas inválidas ou fora da base.
- **Cenários verificados em produção (`scripts/smoke_test_producao.py` + `pytest`):**
  1. **Acesso sem token:** `GET /grafo` e `POST /cardapio/atualizar` sem `Authorization: Bearer` → **`HTTP 401`** (`Token ausente ou inválido.`).
  2. **Entrada inválida:** `POST /perguntar` apenas com espaços → **`HTTP 422`**; `GET /grafo?curso=medicina` → **`HTTP 404`**.
  3. **PDF corrompido (`#60`):** `POST /privacidade/extrair` com payload inválido → **`HTTP 200`** com `recusado: true, motivo: "pdf_invalido"` (sem `500`, sem gravação em disco).
  4. **Pergunta fora da base (`RN-03`) e PII em texto livre:** recusa segura sem alucinação e bloqueio de envio a LLM externo cobertos pelos `415` testes automatizados (`test_regras_negocio.py` e `test_api.py`).

---

## 3. Evidências de integração entre as entregas anteriores {#evidencias-de-integracao-entre-as-entregas}

A **Tabela 1** amarra cada entrega anterior do Challenge 2 ao componente correspondente em execução na aplicação ponta a ponta da Entrega 6.

| Entrega anterior | Capacidade construída | Como aparece integrada na aplicação End-to-End | Evidência verificada na Entrega 6 |
|---|---|---|---|
| **[Entrega 1](../entrega-1/index.md)** | Requisitos (`RF01`–`RF08`), regras de negócio (`RN-01`–`RN-05`) e governança | Recusa fora da base (`RN-03`), citações obrigatórias (`RN-02`), zero coleta de PII (`RN-05`) e fronteira com Grupo 09 | Etapa 5 + logs JSON sem PII + `test_regras_negocio.py` (`415` testes passando) |
| **[Entrega 2](../entrega-2/index.md)** | Base curada (`58` fontes no catálogo, `56` indexadas), chunking (`2.001` chunks), `ChromaDB` (`bge-m3`), `BM25`, coleta SIGAA (`#56`, `#82`) | Alimenta a busca híbrida (`RRF`), `oferta_turmas` (`/turmas`), grafo curricular (`F60`) e hidratação de horários/salas na Minha Semana | `GET /saude` (`chunks: 2001`, `busca: "hibrido"`) + `GET /turmas?limite=3` (`200`) |
| **[Entrega 3](../entrega-3/index.md)** | Verificador factual (`valores_sem_fonte`), redução de alucinação e decomposição `d1-omni` | `Agente Validador` audita todas as respostas antes de exibir no FcteMapping; `d1-omni-600M` decompõe perguntas compostas | Etapa 4 (`subperguntas: 2`, `aprovado: true`, `degradado: false`) |
| **[Entrega 4](../entrega-4/index.md)** | `Orquestrador`, `Agente RU`, `Agente Fluxo`, `Sintetizador`, grafo curricular e cardápio estruturado (`F56`) | Roteia perguntas em paralelo, aciona `cardapio_do_dia`/`grafo_fluxo` e expõe a API v1.0 | Etapas 2 e 4 (`F04` + `F99`, `1,4–1,9 s`, `GET /grafo` `200`) |
| **[Entrega 5](../entrega-5/index.md)** | Multimodalidade (alergênicos visuais `#55`), privacidade LGPD (`#60`), perfil local (`#66`) e Minha Semana (`#59`) | Aviso pré-upload (`Cache-Control: no-store`), extração efêmera de comprovante, Monta-Prato local e alertas proativos (`/proativo` + `/calendario`) | Etapas 1, 2 e 3 (`GET /privacidade/documento`, `POST /proativo`, `GET /cardapio` com alergênicos) |
| **Entrega 6 (esta etapa)** | Integração no portal **FcteMapping**, logs JSON sem PII, hardening OWASP + Bearer global e deploy contínuo em VM Azure | Aplicação navegável de ponta a ponta com HTTPS (Caddy), Watchtower, Groq e `22/22` smoke tests em produção | [Execução e implantação](execucao-e-implantacao.md) + [Monitoramento e erros](monitoramento-e-erros.md) + [Muniz2811/FcteMapping#6](https://github.com/Muniz2811/FcteMapping/pull/6) |

<p class="legenda">Tabela 1. Rastreabilidade da integração entre as Entregas 1 a 6 na aplicação funcional end-to-end.</p>

---

??? abstract "Histórico de revisão"

    | Data | Versão | Descrição | Autor |
    | :---: | :---: | --- | --- |
    | 02/12/2026 | 1.0 | Criação do template de demonstração end-to-end, roteiro de jornada do usuário e matriz de evidências entre entregas | Grupo 04 |
    | 07/12/2026 | 1.1 | Preenchimento das evidências reais ponta a ponta (FcteMapping + VM Azure `vm-rumo-api` + Groq + `d1-omni`) e matriz E1–E6 (#135) | Grupo 04 |
    | 09/12/2026 | 1.2 | Alinhamento da contagem da base para 58 fontes cadastradas (56 indexadas em 2.001 chunks; F56 em JSON e F60 no grafo curricular) | Grupo 04 |
