# Demonstração end-to-end

Esta página reúne o roteiro da **jornada completa do usuário** — desde a entrada de uma solicitação na interface até a resposta final verificada e ações derivadas — e a matriz de **evidências da integração** entre todos os componentes desenvolvidos nas Entregas 1 a 5.

!!! warning "Seção em desenvolvimento — Template a preencher"
    O roteiro abaixo já está estruturado sobre os fluxos reais suportados pelo back-end. Após finalizarmos o projeto de UX/navegação e a interface integrada da Entrega 6, substitua os blocos `[A preencher]` pelas capturas de tela, saídas reais e link do vídeo demonstrativo.

---

## 1. Gravação da demonstração ponta a ponta (Template)

- **Vídeo da jornada completa:** `[A preencher: link ou player do vídeo gravado mostrando a aplicação em funcionamento]`
- **Ambiente da gravação:** `[A preencher: URL local ou implantada, backend LLM ativo e data da gravação]`
- **Duração estimada:** `[A preencher]`

---

## 2. Jornada completa do usuário (Template)

### Etapa 1 — Startup pulável, Home (*Now Bar* + *Now Brief*) e perfil local

- **Objetivo:** mostrar o acesso inicial sem login (`RN-05`), a possibilidade de configurar ou pular o startup (curso, currículo vigente, semestre, grupo do RU, trilha, alergênicos e upload opcional), a *Now Bar* contextual e os cards do dia (*Now Brief*: aulas de hoje, próxima refeição com preço do grupo e próximo feriado).
- **Ação do usuário:** `[A preencher: percorrer ou pular o startup e abrir a tela inicial com perfil salvo no localStorage]`
- **Evidência visual:** `[A preencher: captura de tela do startup pulável e da Home estilo Now Bar]`

### Etapa 2 — Consulta ao Restaurante Universitário (cardápio, alergênicos e preço personalizado)

- **Objetivo:** demonstrar a integração de **PDF oficial + leitura visual de alergênicos (`#55`)** com personalização local de preço e destaque de trilha alimentar (`#66`).
- **Entrada do usuário:** `[A preencher: selecionar data/refeição e/ou perguntar "quanto custa o almoço?" e "quais pratos têm leite?"]`
- **Resposta e evidência de rede:**
  ```text
  [A preencher: resposta exibida na interface + fontes citadas F04/F56 + confirmação de que o grupo não saiu do navegador]
  ```
- **Evidência visual:** `[A preencher: captura de tela do cardápio com destaque de trilha e selos de alergênicos]`

### Etapa 3 — Upload efêmero SIGAA, Minha Semana (`#59` + `#60`) e Fluxograma progressivo

- **Objetivo:** evidenciar o aviso LGPD **antes** do seletor de arquivo (`GET /privacidade/documento`), a extração em memória de Comprovante de Matrícula (`4` campos) e/ou Histórico Escolar (apenas códigos `aprovadas`/`cursando`, descartando notas/IRA/PII), a visualização semanal com **dia sem aula explícito** e alertas *AI-first* (feriado `#57`, janela livre × RU Gama `F03`, intervalo curto, gancho de mapa Grupo 09), além da degradação progressiva da aba **Fluxograma (`/fluxo`)** com ou sem Histórico.
- **Entrada do usuário:** `[A preencher: testar a aba Minha Semana (Seg–Sáb) e tocar em uma disciplina na aba Fluxograma para inspecionar pré-requisitos OU e turmas 2026.2]`
- **Saída verificada:**
  ```text
  [A preencher: lista de turmas extraídas, alerta de janela RU / feriado, estado de dia sem aula e filtros progressivos do Fluxograma]
  ```
- **Evidência visual:** `[A preencher: capturas de tela do aviso pré-upload, grade Minha Semana e Fluxograma mobile]`

### Etapa 4 — Consulta composta multiagente (RU + Fluxo curricular) com validação factual

- **Objetivo:** demonstrar a pergunta composta em linguagem natural percorrendo `Orquestrador` → decomposição → execução paralela (`Agente RU` + `Agente Fluxo` + `grafo_fluxo`) → `Agente Validador` (`valores_sem_fonte == []`) → `Sintetizador` (numeração única `[n]`).
- **Entrada do usuário:** `"Quais pratos do almoço de quarta-feira têm leite ou lactose e quais são os pré-requisitos de Testes de Software?"` (ou pergunta equivalente na interface final).
- **Resposta e trace observados:**
  ```text
  [A preencher: resposta exibida na interface com citações [1]/[2] clicáveis e resumo do trace de execução]
  ```
- **Evidência visual:** `[A preencher: captura de tela da resposta composta + fontes + trace/latência]`

### Etapa 5 — Tratamento de erro e recusa segura (`RN-03` e `#60`)

- **Objetivo:** comprovar estabilidade e honestidade diante de entradas inválidas ou fora da base.
- **Cenários demonstrados:**
  1. Pergunta fora da base (ex.: *"Qual é a senha do Wi-Fi da biblioteca?"*) → recusa segura `RN-03` sem alucinação.
  2. Envio de PDF de Histórico Escolar ou arquivo não-PDF → recusa amigável explicando o motivo, sem gravar arquivo em disco.
  3. `[A preencher: simulação de indisponibilidade/fallback ou erro de rede tratado na interface]`
- **Evidência visual:** `[A preencher: captura de tela dos estados de recusa e erro na interface]`

---

## 3. Evidências de integração entre as entregas anteriores {#evidencias-de-integracao-entre-as-entregas}

A **Tabela 1** amarra cada entrega anterior do Challenge 2 ao componente correspondente em execução na aplicação ponta a ponta da Entrega 6.

| Entrega anterior | Capacidade construída | Como aparece integrada na aplicação End-to-End | Evidência na Entrega 6 |
|---|---|---|---|
| **[Entrega 1](../entrega-1/index.md)** | Requisitos (`RF01`–`RF08`), regras de negócio (`RN-01`–`RN-05`) e governança | Recusa fora da base (`RN-03`), citações obrigatórias (`RN-02`), zero coleta de PII (`RN-05`) e divisão com Grupo 09 | `[A preencher: captura Etapa 5 + testes test_rn.py]` |
| **[Entrega 2](../entrega-2/index.md)** | Base curada (`57` fontes), chunking (`2.001` chunks), `ChromaDB` (`bge-m3`), `BM25`, coleta SIGAA (`#56`) | Alimenta a busca híbrida/BM25, `oferta_turmas` e hidratação de horários/salas na Minha Semana | `[A preencher: captura GET /saude + consulta RAG/SIGAA]` |
| **[Entrega 3](../entrega-3/index.md)** | Verificador factual (`valores_sem_fonte`), redução de alucinação e reescrita multi-hop | `Agente Validador` audita todas as respostas antes de exibir na interface; decomposição separa perguntas compostas | `[A preencher: captura Etapa 4 com valores_sem_fonte = []]` |
| **[Entrega 4](../entrega-4/index.md)** | `Orquestrador`, `Agente RU`, `Agente Fluxo`, `Sintetizador`, grafo curricular e cardápio estruturado (`F56`) | Roteia perguntas em paralelo, gera respostas determinísticas para cardápio/grafo e expõe a API v1.0 | `[A preencher: captura Etapa 2 e Etapa 4 com trace paralelo]` |
| **[Entrega 5](../entrega-5/index.md)** | Multimodalidade (alergênicos visuais `#55`), privacidade LGPD (`#60`), perfil local (`#66`) e Minha Semana (`#59`) | Aviso pré-upload, extração efêmera de comprovante, personalização no navegador e alertas proativos (RU + calendário `#57`) | `[A preencher: captura Etapas 1, 2 e 3]` |
| **Entrega 6 (esta etapa)** | Interface unificada (fluxo de navegação), logs de monitoramento, tratamento de erros e deploy | Amarração de ponta a ponta em uma aplicação navegável, estável e verificável | `[A preencher: link do deploy + vídeo + logs reais]` |

<p class="legenda">Tabela 1. Rastreabilidade da integração entre as Entregas 1 a 6 na aplicação funcional end-to-end.</p>

---

??? abstract "Histórico de revisão"

    | Data | Versão | Descrição | Autor |
    | :---: | :---: | --- | --- |
    | 02/12/2026 | 1.0 | Criação do template de demonstração end-to-end, roteiro de jornada do usuário e matriz de evidências entre entregas | Grupo 04 |
