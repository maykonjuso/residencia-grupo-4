# Entrega 6 · Aplicação Funcional End-to-End

**Semana 6 do Challenge 2.** Foco desta etapa, segundo o enunciado: *construção da primeira Aplicação Funcional End-to-End, integrando os componentes desenvolvidos ao longo do desafio em uma solução única e utilizável, com foco em integração, estabilidade e demonstração de ponta a ponta*, com envio para a pasta da equipe no Teams (canal **`4_Second Challenge`**) até **segunda-feira (07/12/2026), às 8h00**.

!!! info "Status desta documentação"
    Os componentes de back-end, RAG, banco vetorial, multiagente multimodal, privacidade e deploy em nuvem já implementados estão documentados com base no estado real do repositório. Os itens ainda em desenvolvimento nesta semana — em especial o **fluxo de navegação / interface integrada**, a **camada ampliada de logs de monitoramento** e as **evidências finais da jornada ponta a ponta** — estão estruturados como **template (`[A preencher]`)** para atualização progressiva até a entrega.

---

## 1. Escopo e checklist do que foi pedido

### Componentes obrigatórios

- [ ] **Interface (fluxo especificado — implementação em andamento):** protótipo técnico base disponível em `rag/web/demo-perfil.html` + `rag/web/rumo-perfil.js` (`/web`); fluxo de navegação *mobile-first* em **React + Vite** especificado (startup pulável em 3 passos, Home estilo *Now Bar*, 5 abas e comportamento progressivo do Fluxograma; personas de demonstração registradas na [Issue #125](https://github.com/maykonjuso/residencia-grupo-4/issues/125)). ([Ver fluxo de navegação](arquitetura-e-stack.md#fluxo-de-navegacao-e-experiencia-do-usuario-template))
- [x] **Pipeline RAG:** extração de PDFs/HTMLs/tabelas (`extracao.py`), chunking estruturado (`chunking.py`), recuperação híbrida vetorial + léxica com fusão RRF (`indice.py`), reescrita/decomposição de consultas compostas (`reescrita.py`) e geração com verificador determinístico de fidelidade (`geracao.py`). ([Ver arquitetura](arquitetura-e-stack.md))
- [x] **Banco vetorial:** `ChromaDB` (índice HNSW, distância cosseno) com embeddings `BAAI/bge-m3` (`1.024` dimensões) combinado a índice léxico `BM25` sobre `2.001` chunks de `56` fontes indexadas (`57` documentos oficiais cadastrados em `rag/catalogo.yaml`, mais `F56` em JSON estruturado). ([Ver arquitetura](arquitetura-e-stack.md))
- [x] **Integração com LLM:** suporte unificado a execução local (`Qwen2.5-7B-Instruct` via `transformers`/`hf` ou `ollama`), API externa compatível com OpenAI/OpenRouter (`openai`) com bloqueio LGPD para dados pessoais e modo determinístico `extrativo` como fallback seguro. ([Ver stack](arquitetura-e-stack.md#stack-tecnologica-utilizada))
- [x] **Workflow multiagente multimodal:** `Orquestrador` com decomposição, roteamento híbrido, execução paralela de `Agente RU` e `Agente Fluxo`, validação factual ativa (`Agente Validador`) e composição (`Sintetizador`), integrando Texto, PDF oficial + leitura visual de alergênicos (`#55`), oferta SIGAA (`#56`), calendário (`#57`), Minha Semana (`#59`) e upload efêmero LGPD (`#60`). ([Ver arquitetura](arquitetura-e-stack.md))
- [ ] **Logs de monitoramento (parcial — template para consolidação):** já dispõe de `Trace` estruturado por consulta (`POST /perguntar?trace=true`), telemetria operacional em `GET /saude` e `logging` em `api.py`/`cardapio.py`; middleware de logs estruturados por requisição e evidências de monitoramento em execução estão preparados como template. ([Ver monitoramento e erros](monitoramento-e-erros.md))
- [x] **Tratamento básico de erros:** fallback automático de backend LLM (`_executar_com_fallback()`), degradação graciosa por agente em perguntas compostas, validação Pydantic (`422`), autenticação Bearer (`401`), recusa segura fora da base (`RN-03`), recusa controlada de PDFs inválidos ou histórico escolar (`#60`) e proteção com cooldown contra falhas de scraping do RU. ([Ver monitoramento e erros](monitoramento-e-erros.md#tratamento-basico-de-erros))

### Documentação técnica

- [x] **Arquitetura de alto nível da solução:** visão ponta a ponta conectando interface, API HTTP, orquestrador multiagente multimodal, ferramentas determinísticas, banco vetorial e LLM. ([Ver arquitetura e stack](arquitetura-e-stack.md))
- [x] **Referência da API do back-end:** contrato completo de todas as 11 rotas HTTP em `rag/rumo_rag/api.py`, autenticação Bearer, CORS, variáveis de ambiente, payloads de requisição/resposta e extensões planejadas da Entrega 6. ([Ver API do back-end](api-backend.md))
- [x] **Stack tecnológica utilizada:** inventário consolidado de bibliotecas, modelos, persistência, testes e hospedagem. ([Ver stack tecnológica](arquitetura-e-stack.md#stack-tecnologica-utilizada))
- [x] **Instruções para execução e implantação:** passo a passo reproduzível para ambiente local (leve e completo), testes automatizados e deploy no Render e na Vercel, com seção template para URLs e smoke tests do ambiente final. ([Ver execução e implantação](execucao-e-implantacao.md))

### Demonstração

- [ ] **Jornada completa do usuário (template):** roteiro estruturado da entrada da solicitação até a resposta final e ações derivadas, pronto para receber capturas de tela, gravação e saídas reais da interface final. ([Ver demonstração](demonstracao.md))
- [ ] **Evidência da integração entre entregas anteriores (template):** matriz vinculando Entregas 1 a 5 à aplicação ponta a ponta da Entrega 6, pronta para anexar as evidências finais. ([Ver demonstração](demonstracao.md#evidencias-de-integracao-entre-as-entregas))

---

## 2. Panorama de maturidade dos componentes

| Componente obrigatório | Estado atual | Base já entregue no repositório | O que falta fechar na Entrega 6 |
|---|---|---|---|
| **Interface** | **Em andamento (template)** | SDK local `rag/web/rumo-perfil.js` + protótipo `rag/web/demo-perfil.html` (`/web`) | Projetar fluxo de navegação e implementar telas/experiência unificada consumindo a API |
| **Pipeline RAG** | **Implementado** | `extracao.py`, `chunking.py`, `indice.py`, `reescrita.py`, `geracao.py` | Conectar na interface final e registrar evidências na demonstração |
| **Banco vetorial** | **Implementado** | `ChromaDB` (`BAAI/bge-m3`) + `BM25` (`RRF`) sobre `2.001` chunks (`56` fontes) | Reindexação opcional em deploy completo; deploy leve usa `BM25` validado |
| **Integração com LLM** | **Implementado** | `hf`, `ollama`, `openai`/OpenRouter + fallback `extrativo` + bloqueio LGPD | Validar latência e estabilidade no ambiente implantado |
| **Workflow multiagente multimodal** | **Implementado** | `Orquestrador`, `Agente RU`, `Agente Fluxo`, `Agente Validador`, `Sintetizador`, alergênicos, SIGAA, calendário, `#59`/`#60` | Exercitar todas as jornadas via interface unificada |
| **Logs de monitoramento** | **Parcial (template)** | `GET /saude`, `Trace` em `/perguntar?trace=true`, `logging` em `api.py`/`cardapio.py` | Padronizar log estruturado de requisições HTTP (sem PII) e anexar amostras reais |
| **Tratamento básico de erros** | **Implementado (back-end) / Template (UI)** | Fallback de LLM, degradação graciosa, `401`/`422`, recusa segura, validação PDF | Implementar estados visuais de erro/loading/recusa na nova interface |

<p class="legenda">Tabela 1. Diagnóstico de maturidade dos componentes obrigatórios da Entrega 6.</p>

---

## 3. Navegação da Entrega 6

1. [Arquitetura e stack tecnológica](arquitetura-e-stack.md): Arquitetura de alto nível end-to-end, mapa de endpoints do back-end, fluxo de navegação/UX e stack tecnológica completa.
2. [Referência da API do back-end](api-backend.md): Especificação completa dos 11 endpoints HTTP atuais (`FastAPI`), schemas de entrada/saída, autenticação, CORS, variáveis de ambiente e extensões planejadas.
3. [Monitoramento e tratamento de erros](monitoramento-e-erros.md): Telemetria, traces, template de logs estruturados e matriz de tratamento de falhas no back-end e na interface.
4. [Execução e implantação](execucao-e-implantacao.md): Guias de execução local (modo leve e completo), testes automatizados, deploy no Render e na Vercel e template de validação em produção.
5. [Demonstração end-to-end](demonstracao.md): Template da jornada completa do usuário, vídeo demonstrativo e matriz de evidências integrando as Entregas 1 a 6.

---

??? abstract "Histórico de revisão"

    | Data | Versão | Descrição | Autor |
    | :---: | :---: | --- | --- |
    | 02/12/2026 | 1.0 | Estrutura inicial da Entrega 6 (Aplicação Funcional End-to-End), consolidando componentes prontos e templates para UX, logs e demonstração | Grupo 04 |
    | 02/12/2026 | 1.1 | Adição da página de referência completa da API HTTP do back-end (`api-backend.md`) na Entrega 6 | Grupo 04 |
