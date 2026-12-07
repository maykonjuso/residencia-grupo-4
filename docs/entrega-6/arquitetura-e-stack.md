# Arquitetura de alto nível e stack tecnológica

Esta página descreve a arquitetura ponta a ponta da aplicação **RUmo**, o contrato real exposto pelo back-end para sustentar a experiência do usuário, o espaço reservado para o **fluxo de navegação da interface** e a **stack tecnológica** utilizada em cada camada.

---

## 1. Arquitetura de alto nível da solução

A **Figura 1** apresenta a integração completa entre a interface do estudante, a API HTTP (`FastAPI`), o orquestrador multiagente multimodal, as bases estruturadas e vetoriais, a camada de LLM e a observabilidade.

```mermaid
flowchart TD
    U["Estudante (Navegador)"] --> UI["Interface Web + SDK Local (rumo-perfil.js + localStorage)"]
    UI -->|"HTTP JSON / PDF em RAM"| API["API FastAPI (rag/rumo_rag/api.py)"]

    API -->|"GET /saude · ?trace=true"| MON["Monitoramento, Logs e Tratamento de Erros"]
    API -->|"POST /privacidade/extrair (RAM)"| PRIV["Extrator Efemero SIGAA (#60 · sem disco/banco)"]
    API -->|"POST /minha-semana"| SEM["Planejador Minha Semana (#59 · alertas AI-first)"]
    API -->|"GET /cardapio · /precos · /calendario"| DET["Consultas Diretas Deterministicas"]
    API -->|"POST /perguntar"| ORQ["Orquestrador Multiagente (orquestrador.py)"]

    ORQ -->|"Decomposicao e roteamento hibrido"| RU["Agente RU (cardapio, precos, alergenicos)"]
    ORQ -->|"Execucao em paralelo"| FLX["Agente Fluxo (grafo, SIGAA, calendario, agenda)"]

    RU --> JSON_RU["cardapio_semanal.json (F56) + dados/cardapios/"]
    FLX --> GRAFO["grafo_curricular.json + fcte_2026-2.json + calendario_academico.json"]
    RU --> RAG["Busca Hibrida: ChromaDB (bge-m3) + BM25 (RRF)"]
    FLX --> RAG

    RU --> LLM["Camada de LLM (Local hf/ollama, OpenRouter ou fallback extrativo)"]
    FLX --> LLM
    PRIV -.->|"Bloqueio LGPD: perfil nunca vai a LLM externo"| LLM

    RU --> VAL["Agente Validador (RN-02 citacao + valores_sem_fonte)"]
    FLX --> VAL
    VAL -->|"Aprovado ou reparo (max. 1 tentativa)"| SINT["Sintetizador (numeracao unica [n] e composicao)"]
    SINT --> API
    API --> UI
```

<p class="legenda">Figura 1. Arquitetura de alto nível end-to-end da aplicação RUmo.</p>

### Principais decisões arquiteturais de integração

- **Separação entre dados institucionais e dados pessoais (`RN-05` / `#60`):** o perfil do estudante (grupo de subsídio do RU, trilha alimentar, curso, semestre e até `4` campos por turma matriculada) permanece exclusivamente no `localStorage` do navegador. Documentos enviados ao fallback `POST /privacidade/extrair` são processados em memória (`io.BytesIO`, limite `5 MB`) e descartados imediatamente, sem persistência em servidor e sem envio a LLM externo.
- **Consultas determinísticas antes do RAG:** cardápio semanal (`F56`), histórico semanal (`rag/dados/cardapios/`), tabela de preços (`F04`), calendário acadêmico (`#57`), oferta pública de turmas (`#56`) e grafo curricular (`#61`) respondem por ferramentas determinísticas, eliminando alucinação em datas, valores, alergênicos e pré-requisitos.
- **Compatibilidade com dois perfis de execução:** o mesmo código-fonte roda tanto no **modo completo** (GPU local + `ChromaDB` com `BAAI/bge-m3` + `Qwen2.5-7B-Instruct`) quanto no **modo leve** para nuvem gratuita (`BM25` + provedor OpenAI/OpenRouter ou fallback `extrativo`, cabendo em `512 MB` de RAM).

---

## 2. Mapa de capacidades do back-end (base para o design da UX)

A **Tabela 1** resume todas as rotas reais disponíveis em `rag/rumo_rag/api.py`, servindo de mapa direto para projetar cada tela e fluxo de navegação da interface. Os schemas completos de requisição/resposta, parâmetros, autenticação, CORS e exemplos estão em [Referência da API do back-end](api-backend.md).

| Rota HTTP | Método | Propósito na aplicação | Uso previsto na interface |
|---|---|---|---|
| `/` | `GET` | Descoberta do serviço e lista de rotas ativas | Diagnóstico / verificação de conectividade |
| `/saude` | `GET` | Estado da API, backend ativo, quantidade de chunks e sincronização do cardápio | Indicador de status / monitoramento operacional |
| `/perguntar` | `POST` | Consulta em linguagem natural via `Orquestrador` (contrato v1.0, `trace` opcional) | Tela principal de chat/assistente com selos de fonte `[n]` |
| `/grafo` | `GET` | Lista os 5 cursos (8 currículos SIGAA) ou retorna o grafo completo (`nos`, `arestas`, `gargalos`, `caminho_critico`) | Aba **Fluxograma** e seletor de curso/currículo no onboarding |
| `/grafo/progresso` | `POST` | Cálculo stateless de progresso, matérias liberadas (`OU`) e `destrava_com_cursando` | Filtros progressivos da aba **Fluxograma** sem persistir dados |
| `/turmas` | `GET` | Consulta filtrável (`codigo`, `dia`, `busca`) sobre a oferta SIGAA `2026.2` (`F59`) | *Bottom-sheet* de turmas e seletor de turma na *Minha Semana* |
| `/proativo` | `POST` | Cartão contextual único determinístico do Milton (Issue `#65`, sem LLM, dispensável) | *Now Bar* contextual na tela **Início** |
| `/cardapio` | `GET` | Cardápio estruturado por data e refeição com trilhas e alergênicos (`F56` + histórico) | Tela/cartão de Cardápio do Dia e filtro por trilha/alergênico |
| `/cardapio/atualizar` | `POST` | Disparo autenticado (`Bearer`) de sincronização manual do cardápio da semana | Ação administrativa / manutenção |
| `/precos` | `GET` | Tabela oficial de preços do RU por grupo (`I`–`IV`) com procedência | Cálculo local de preço personalizado no navegador (`rumo-perfil.js`) |
| `/calendario` | `GET` | Consulta determinística de feriados, recesso, ponto facultativo e vigência (`#57`) | Banner de status do dia letivo e cruzamento com a agenda |
| `/privacidade/documento` | `GET` | Texto oficial de aviso pré-upload e schema permitido (`#60`) | Aviso LGPD exibido obrigatoriamente **antes** do seletor de PDF |
| `/privacidade/extrair` | `POST` | Extração efêmera em RAM de Comprovante de Matrícula SIGAA (`4` campos) | Upload do comprovante com descarte imediato em memória |
| `/minha-semana` | `POST` | Grade semanal (`seg`–`sáb`), dia sem aula explícito e alertas AI-first (`#59`) | Tela **Minha Semana** com abas por dia, janela RU e gancho de mapa |
| `/web` | `GET` | Arquivos estáticos do SDK (`rumo-perfil.js`) e interface web | Hospedagem integrada do front-end leve pela própria API |

<p class="legenda">Tabela 1. Rotas HTTP disponíveis no back-end do RUmo para consumo pela interface.</p>

---

## 3. Fluxo de navegação e experiência do usuário {#fluxo-de-navegacao-e-experiencia-do-usuario-template}

A interface da Entrega 6 está especificada como uma aplicação web **React + Vite com foco *mobile-first*** (adaptável para desktop), consumindo diretamente as rotas da **Tabela 1** e persistindo o perfil exclusivamente no `localStorage` do navegador (`RN-05`, sem login).

### 3.1. Princípios de experiência do usuário

- **Zero login e startup pulável (`RN-05`):** o primeiro acesso oferece um *wizard* rápido de configuração local, mas o estudante pode pular em qualquer passo e usar o app em modo anônimo/genérico.
- **Informações vivas antes de perguntar (*Now Bar* + *Now Brief*):** inspirada no conceito da *Samsung Now Bar*, a tela inicial antecipa o que importa no momento (próxima aula, status e preço do RU, próximo feriado e alertas proativos) junto ao campo direto do agente **Milton**.
- **Aprimoramento progressivo sem becos sem saída:** nenhuma aba da *Navigation Bar* fica bloqueada se o usuário optar por não enviar documentos; cada aba se adapta ao que foi informado.
- **Transparência e LGPD (`#60`):** aviso claro antes de qualquer seletor de PDF, selos clicáveis `[n]` em todas as respostas do agente, botão de **Apagar perfil** em 1 clique e suporte planejado a 3 personas fictícias para demonstração ([Issue #125](https://github.com/maykonjuso/residencia-grupo-4/issues/125)).

### 3.2. Etapa 0 — Startup / Onboarding de perfil (3 passos puláveis)

| Passo | Dados coletados localmente (`localStorage`) | Efeito na experiência |
|---|---|---|
| **1. Vida acadêmica** | **Curso** (5 engenharias FCTE + PPGEB), **Currículo vigente** (ex.: Software pós-2024/2, Automotiva 2027+) e **Semestre atual** (`1`–`12`) | Configura `curso`, `curriculo_id` e `vigencia` no chat (`/perguntar`) e seleciona automaticamente o grafo do curso na aba **Fluxo** |
| **2. Restaurante Universitário** | **Grupo de subsídio (`I`–`IV`)**, **Trilha alimentar** (`Padrão`, `Ovolacto`, `Vegano`) e **Alergênicos a evitar** (10 alergênicos ANVISA) | Calcula o preço exato do estudante no navegador (`GET /precos`), ordena pratos pela trilha e destaca alertas de alergênicos no cardápio e no Monta-Prato |
| **3. Documentos SIGAA (opcional)** | **Aviso LGPD pré-upload** (`GET /privacidade/documento`) + envio efêmero de **Comprovante de Matrícula** e/ou **Histórico Escolar** | **Comprovante** → extrai só `(codigo, turma, horario, sala)` para a *Minha Semana*. **Histórico (modo efêmero planejado)** → extrai apenas códigos `aprovadas` e `cursando` (descartando notas, menções, IRA, reprovações e PII em RAM) para o *Fluxograma* |

<p class="legenda">Tabela 2. Estrutura do startup opcional de configuração de perfil no navegador.</p>

### 3.3. Mapa de telas e fluxo de navegação

No celular, a navegação principal utiliza uma **Bottom Navigation Bar** fixa com **5 destinos** (`Início`, `Milton`, `RU`, `Semana`, `Fluxo`) e um avatar/pílula no topo para **Perfil & Privacidade**; no desktop, os mesmos destinos migram para uma barra lateral compacta.

```mermaid
flowchart TD
    START["Abertura do App (mobile-first)"] --> CHECK{"Perfil salvo no localStorage?"}
    CHECK -->|"Nao (1o acesso)"| ONB["Startup em 3 passos (com botao Pular)"]
    ONB --> HOME
    CHECK -->|"Sim"| HOME["Tab 1: Inicio (Now Bar + Now Brief + Milton)"]

    HOME -->|"Avatar no topo"| PERFIL["Perfil, Privacidade e Saude (/perfil)"]
    HOME -->|"Enviar pergunta / chip"| AGENTE["Tab 2: Agente Milton (/agente)"]
    HOME -->|"Cardapio completo"| RU["Tab 3: RU Gama (/cardapio)"]
    HOME -->|"Grade semanal"| SEMANA["Tab 4: Minha Semana (/semana)"]
    HOME -->|"Progresso / grade"| FLUXO["Tab 5: Fluxograma e Turmas (/fluxo)"]

    SEMANA -.->|"Adaptador plugavel Grupo 09"| MAPA["Mapa e Rotas FCTE (FcteMapping)"]
    FLUXO -->|"Toque na disciplina"| SHEET["Bottom-Sheet: Pre-req (OU), Destrava e Turmas 2026.2"]
    AGENTE -->|"Toque em [n]"| FONTE["Bottom-Sheet: Fonte oficial, pagina, link e Trace"]
```

<p class="legenda">Figura 2. Fluxo de navegação mobile-first da aplicação RUmo.</p>

### 3.4. Aprimoramento progressivo do Fluxograma (`/fluxo`) e da Minha Semana (`/semana`)

Como o **Comprovante de Matrícula** informa apenas as turmas em curso (sem histórico de aprovadas) e o **Histórico Escolar** não informa turma/horário/sala, as duas abas se adaptam de forma simétrica sem bloquear a navegação e sem presumir dados não informados:

| Situação dos documentos no perfil | Comportamento na aba **Fluxograma (`/fluxo`)** | Comportamento na aba **Minha Semana (`/semana`)** |
|---|---|---|
| **Nenhum documento** *(pulou upload)* | **Modo Explorador:** todas as disciplinas por semestre, pré-requisitos (`OU` e setas tracejadas), gargalos e oferta `2026.2` (`GET /turmas`), com opção de **marcar cursadas manualmente** no `localStorage`. | Exibe abas `Seg`–`Sáb` com estado explícito de dia sem aula e atalho para enviar Comprovante de Matrícula. |
| **Só Comprovante de Matrícula** *(sem Histórico)* | Destaca matérias **Cursando agora** e adapta filtros para `Cursando`, `O que destrava neste semestre`, `Gargalos` e `Todas` — **nunca presume** pré-requisitos anteriores como aprovados sem ação explícita do estudante. | **Modo Completo:** grade semanal com horários, salas, alertas AI-first (janela RU, feriado, intervalo curto) e gancho do mapa Grupo 09. |
| **Só Histórico Escolar efêmero** *(sem Comprovante)* | **Modo Completo:** progresso do curso (`X/Y`), caminho crítico restante e filtros `Liberadas agora`, `Cursando`, `Cursadas`, `Faltam` e `Gargalos`. | **Modo Assistido:** lista disciplinas `cursando` e consulta `GET /turmas` para o estudante escolher sua turma em 1 toque e montar a semana. |
| **Comprovante + Histórico** *(ou marcação manual)* | **Modo Completo + detecção de choque:** cruza disciplinas liberadas com turmas ofertadas em `2026.2` que não conflitam com a semana atual. | **Modo Completo** integrado ao progresso curricular e aos alertas do *Now Brief*. |

<p class="legenda">Tabela 3. Matriz de comportamento progressivo das abas Fluxograma e Minha Semana conforme os documentos compartilhados.</p>

### 3.5. Inventário de telas e extensões planejadas no back-end

| Tela / Rota | Endpoints consumidos | Principais componentes | Status |
|---|---|---|---|
| **Startup (`/onboarding`)** | `GET /privacidade/documento`, `POST /privacidade/extrair` | Wizard em 3 passos, botão *Pular*, aviso LGPD pré-upload e (futuro `#125`) seletor de 3 personas | Especificado (a implementar) |
| **Início (`/`)** | `GET /saude`, `GET /calendario`, `GET /cardapio`, `GET /precos`, `POST /minha-semana`, `GET /grafo` | *Now Bar* contextual, cards do dia (*Now Brief*: matérias de hoje, próxima refeição + preço, próximo feriado, progresso) e entrada rápida do **Milton** | Especificado (a implementar) |
| **Milton (`/agente`)** | `POST /perguntar` | Chat multiagente, chips por eixo, *bottom-sheet* de fontes `[n]` clicáveis, toggle de *Trace* e recusa segura (`RN-03`) | Especificado (a implementar) |
| **RU Gama (`/cardapio`)** | `GET /cardapio`, `GET /precos`, `POST /perguntar` (`montar_prato`) | Seletor de data (com histórico) e refeição, destaque da trilha, alertas dos 10 alergênicos, preço do grupo e botão *Montar meu prato* | Especificado (a implementar) |
| **Minha Semana (`/semana`)** | `POST /minha-semana`, `GET /calendario`, `GET /turmas`, `POST /privacidade/extrair` | Abas `Seg`–`Sáb`, dia sem aula explícito, alertas AI-first, reupload efêmero e link plugável de mapa Grupo 09 | Especificado (protótipo base em `/web`) |
| **Fluxograma (`/fluxo`)** | `GET /grafo` *(planejado)*, `GET /turmas` *(planejado)* | Grade mobile por semestre, filtros adaptativos, marcação manual local e *bottom-sheet* de pré-requisitos (`OU`), dependentes e turmas `2026.2` | Especificado (a implementar) |
| **Perfil & Privacidade (`/perfil`)** | `GET /privacidade/documento`, `GET /saude` + `localStorage` | Edição completa do perfil, reupload de documentos, *Apagar tudo* em 1 clique, transparência LGPD e status da API | Especificado (protótipo base em `/web`) |

<p class="legenda">Tabela 4. Especificação de telas, contratos consumidos e status de implementação da Entrega 6.</p>

Todas as extensões de back-end necessárias para sustentar as 5 abas foram implementadas no PR `#127`:

1. **`GET /grafo` e `POST /grafo/progresso`:** expõem os 5 cursos / 8 currículos oficiais SIGAA (`#82`), gargalos, caminho crítico, matérias liberadas (`OU`) e `destrava_com_cursando`.
2. **`GET /turmas`:** consulta filtrável sobre `fcte_2026-2.json` (`codigo`, `dia`, `busca`, `limite`).
3. **`POST /proativo` (`#65`):** cartão contextual único determinístico sem LLM, com dispensa por dia e procedência oficial.
4. **Middleware de logs estruturados JSON sem PII** (`X-Request-Id` em `stdout`), **autenticação Bearer global** (`RUMO_API_TOKEN`) + **hardening OWASP** (`429`/`413`/headers) + **imagem Docker em 2 camadas no GHCR** implantada em **VM Azure (`Standard_B2s_v2` · `2 vCPU / 8 GiB RAM`, Azure for Students) com Caddy HTTPS e Watchtower**, rodando busca híbrida (`ChromaDB` + `BAAI/bge-m3` + `BM25`) e `LiquidAI/d1-omni-600M`, mantendo a extração de Histórico Escolar estritamente no navegador conforme `#60`.

---

## 4. Stack tecnológica utilizada {#stack-tecnologica-utilizada}

A **Tabela 5** consolida todas as tecnologias empregadas na aplicação end-to-end do RUmo.

| Camada | Tecnologia / Biblioteca | Versão / Modelo adotado | Papel na solução |
|---|---|---|---|
| **Linguagem e runtime (back-end)** | Python | `3.12` | Runtime principal do pipeline RAG, agentes, coleta e API |
| **API HTTP e validação** | FastAPI, Uvicorn, Pydantic v2 | `fastapi>=0.110`, `uvicorn>=0.29` | Endpoints REST, CORS, validação de contrato v1.0 e arquivos estáticos (`/web`) |
| **Interface e SDK cliente** | React + Vite (*mobile-first*, planejado para Entrega 6) + SDK `rumo-perfil.js` (`localStorage`) | ES Modules + `localStorage` (protótipo base em `rag/web/`) | Startup pulável, *Now Bar*, navegação em 5 abas, perfil local (LGPD), cálculo local de preço e extrator client-side SIGAA |
| **Embeddings e busca vetorial** | `sentence-transformers` + `ChromaDB` | `BAAI/bge-m3` (`1.024` dim., HNSW cosseno) | Recuperação semântica no modo completo (`hibrido`/`denso`) |
| **Busca léxica e fusão** | `rank_bm25` + RRF (`k=60`) | `rank_bm25>=0.2` | Recuperação exata de datas, códigos de disciplina e valores; operação leve sem GPU |
| **LLMs (geração e decomposição)** | `transformers`/`bitsandbytes`, `Ollama`, API OpenAI-compatible (Groq / OpenRouter) | `Qwen2.5-7B-Instruct` (local), `openai/gpt-oss-20b` (Groq em produção), `LiquidAI/d1-omni-600M` (roteamento/decomposição) | Redação ancorada em evidências com fallback `extrativo` determinístico |
| **Processamento multimodal e dados** | `pypdf`, `pdfplumber`, `Pillow`, `NetworkX`, `jsonschema`, `PyYAML` | `pypdf>=5`, `pdfplumber>=0.11`, `pillow>=10`, `networkx>=3.0`, `jsonschema>=4` | Extração de PDFs oficiais e comprovantes efêmeros em RAM, detecção visual de alergênicos (`24×24 px`), grafo curricular e validação de schemas |
| **Observabilidade e logs** | `logging` (stdlib Python) + `Trace` estruturado | `rumo.api`, `GET /saude`, `?trace=true`, `X-Request-Id` | Logs estruturados JSON sem PII em `stdout`, latências, validação factual e degradação graciosa |
| **Testes e CI** | `pytest`, `httpx` (`TestClient`), `node --test`, GitHub Actions | `pytest>=8.0`, `httpx>=0.27`, Python `3.12`, Node `22` | Suíte automatizada sem rede/GPU (`415` testes Python + Node) e `scripts/smoke_test_producao.py` (`22/22` em produção) |
| **Documentação e hospedagem** | MkDocs Material, GitHub Pages, Azure VM + Caddy + Watchtower (Docker / GHCR 2 camadas), FcteMapping, Render, Vercel | `mkdocs.yml`, `Dockerfile.base`, `Dockerfile`, `.github/workflows/docker-api.yml`, `render.yaml`, `rag/vercel.json` | Back-end completo (híbrido + `d1-omni`) em VM Azure `Standard_B2s_v2` (`8 GiB`, Azure for Students) com HTTPS automático, integrado ao portal FcteMapping e GitPage no GitHub Pages |

<p class="legenda">Tabela 5. Stack tecnológica consolidada da aplicação RUmo.</p>

---

??? abstract "Histórico de revisão"

    | Data | Versão | Descrição | Autor |
    | :---: | :---: | --- | --- |
    | 02/12/2026 | 1.0 | Arquitetura de alto nível, mapa de endpoints, template de fluxo de navegação/UX e stack tecnológica da Entrega 6 | Grupo 04 |
    | 02/12/2026 | 1.1 | Especificação completa do fluxo de navegação mobile-first (React + Vite, startup pulável, Now Bar/Now Brief, 5 abas, aprimoramento progressivo do Fluxograma/Semana e Issue #125) | Grupo 04 |
    | 02/12/2026 | 1.2 | Referência cruzada para a documentação detalhada da API HTTP do back-end (`api-backend.md`) | Grupo 04 |
    | 04/12/2026 | 1.3 | Atualização do mapa de rotas (`/grafo`, `/grafo/progresso`, `/turmas`, `/proativo`), middleware JSON e hospedagem HF Spaces Docker 16 GB + Vercel (PR #127) | Grupo 04 |
    | 04/12/2026 | 1.4 | Atualização da hospedagem gratuita do back-end para Azure Container Apps (Azure for Students · 4 vCPU / 8 GiB + GHCR) no lugar de HF Spaces Docker (PR #127) | Grupo 04 |
    | 07/12/2026 | 1.5 | Alinhamento da stack de produção com VM Azure (`Standard_B2s_v2` + Caddy + Watchtower + GHCR 2 camadas), Groq (`openai/gpt-oss-20b`), Bearer global e portal FcteMapping (#135) | Grupo 04 |
