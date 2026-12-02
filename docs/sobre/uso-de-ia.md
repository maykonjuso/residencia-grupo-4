# Declaração de uso de IA

Em nome da transparência, o grupo declara como ferramentas de IA foram usadas neste trabalho,
até a Entrega 4: no apoio ao trabalho do grupo (Tabela 1) e dentro do próprio RUmo (Tabela 2).

## No trabalho do grupo

| Onde | Ferramenta | Uso | Revisão humana |
|---|---|---|---|
| Transcrição da reunião com o mentor | Whisper (faster-whisper, modelo *medium*, local) | Transcrever o vídeo da reunião para extrair as decisões sobre a divisão com o Grupo 09 | O grupo confere as decisões registradas em [Divisão com o Grupo 09](../visao/escopo-grupos.md) |
| Apoio à escrita e ao código | Assistente de programação com IA (Claude Code) | Pesquisa de fontes oficiais, rascunho do código do protótipo e desta GitPage | O grupo revisa textos, código e transcrições antes da entrega; todo código entra por PR aprovado por um colega |
| Avaliação da Entrega 3 | Qwen2.5-7B-Instruct (local) | Juiz semântico para detecção de contradições e suporte factual | Validação amostral humana pelo grupo nas 32 perguntas |

<p class="legenda">Tabela 1. Uso de IA no trabalho do grupo.</p>

## Dentro do RUmo

A **Tabela 2** lista todos os modelos que o RUmo usa ou usou, e **onde** cada um roda. A coluna
"Onde roda" importa por causa da regra RN-04: por padrão, nada sai da máquina.

| Papel | Modelo | Onde roda | Uso | Como foi verificado |
|---|---|---|---|---|
| Embeddings | `BAAI/bge-m3` | Local (GPU) | Vetores da busca densa e híbrida | Comparação medida com o `intfloat/multilingual-e5-base`, descartado na Entrega 2 ([embeddings](../entrega-2/embeddings.md)) |
| Geração e decomposição (padrão local) | `Qwen/Qwen2.5-7B-Instruct`, 4 bits | Local (GPU, `transformers`) | Redige a resposta só a partir dos trechos recuperados, com citação `[n]`, e divide perguntas compostas | Métricas de [fidelidade e alucinação](../entrega-3/fidelidade-e-alucinacao.md) |
| Geração na demonstração da Entrega 4 | `qwen2.5:7b` | Local (Ollama) | Respostas dos Casos 5 e 6 da [demonstração](../entrega-4/demonstracao.md), incluindo as 12 perguntas múltiplas | Respostas auditadas pelo Agente Validador e registradas na página da demonstração |
| Classificador de pergunta composta e de domínio | `LiquidAI/d1-omni-600M` | Local (CPU ou GPU); **desligado na API publicada** (`RUMO_USAR_D1=0`) | Decide se a pergunta tem mais de um assunto (limiar 0,39) e, quando as regras por palavra-chave não decidem, se ela é do RU ou do fluxo (limiar 0,60) | Perguntas de roteamento da Entrega 4 ([arquitetura](../entrega-4/arquitetura-agentes.md)) |
| Geração e decomposição na API publicada | `nvidia/nemotron-3.5-lightning:free`, via OpenRouter | **Serviço externo** | É o LLM da API no Render (`POST /perguntar`), que o portal do Grupo 09 consulta. Ali a busca é só BM25, sem embeddings; se a API externa falhar, a resposta cai no modo extrativo, sem LLM | Mesmo Agente Validador do modo local; configuração em `render.yaml` |

<p class="legenda">Tabela 2. Modelos de IA usados pelo RUmo até a Entrega 4.</p>

Três partes do RUmo parecem IA, mas **não usam modelo**: o Agente Validador (regras sobre
números, códigos e citações), a leitura dos ícones de alergênicos do cardápio (comparação de
pixels com a legenda do próprio PDF) e o cálculo de pré-requisitos pelo grafo curricular.

!!! warning "Na API publicada, a pergunta sai para um serviço externo"
    No modo local (CLI e demonstração), nenhuma pergunta sai da máquina. A **API publicada no
    Render é a exceção**: ela foi configurada de propósito com `RUMO_LLM_BACKEND=openai`
    apontando para o OpenRouter, como a RN-04 permite. Nela, **a pergunta do estudante e os
    trechos oficiais recuperados são enviados ao OpenRouter** para decompor a pergunta e
    redigir a resposta.

    - Nenhum dado de identidade vai junto: o RUmo não tem login e não associa a pergunta a
      uma pessoa (RN-05).
    - Respostas que usam o perfil do estudante ("Minha Semana") **não** são enviadas a LLM
      externo: nesse caso a resposta é a saída determinística da ferramenta
      ([privacidade](../entrega-5/privacidade-documentos.md)).
    - O que o OpenRouter e o provedor do modelo fazem com o texto recebido segue as políticas
      deles, que o grupo não controla. Por isso, quem pergunta pela API não deve escrever dado
      pessoal na pergunta.

!!! warning "Responsabilidade"
    As transcrições dos fluxogramas (F16 e F23) e as decisões de escopo foram feitas com apoio de IA e precisam de conferência do grupo. A fonte final de grades e pré-requisitos é sempre o SIGAA.

??? abstract "Histórico de revisão"

    | Data | Versão | Descrição | Autor |
    | :---: | :---: | --- | --- |
    | 09/11/2026 | 1.0 | Declaração inicial de uso de IA (Entrega 2) | Grupo 04 |
    | 11/11/2026 | 1.1 | Inclusão do uso de IA para decomposição de consultas e juiz de fidelidade (Entrega 3) | Grupo 04 |
    | 02/12/2026 | 1.2 | Modelos até a Entrega 4 (Tabela 2): d1-omni-600M, qwen2.5:7b via Ollama, e5-base comparado e descartado, e o LLM externo da API publicada (OpenRouter), com aviso de que ali a pergunta sai da máquina (Issue #100) | Gabriella Oliveira |
