# Interface: FcteMapping como front-end do RUmo

**Decisão (07/12/2026):** o Épico E8 ([#130](https://github.com/maykonjuso/residencia-grupo-4/issues/130)) não ganha um `frontend/` próprio neste repositório. A interface do RUmo passa a ser o **FcteMapping** (portal do mapa 3D da FCTE, Grupo 09), que já é React + Vite + TypeScript, *mobile-first*, sem login e com dados guardados só no aparelho (`localStorage`). A integração está em [Muniz2811/FcteMapping#6](https://github.com/Muniz2811/FcteMapping/pull/6).

!!! success "Integração concluída"
    O PR [Muniz2811/FcteMapping#6](https://github.com/Muniz2811/FcteMapping/pull/6) foi mergeado e validado ponta a ponta contra a API do RUmo em produção (`https://rumo-api-fcte.chilecentral.cloudapp.azure.com`) com `RUMO_API_TOKEN` ativo ([#135](https://github.com/maykonjuso/residencia-grupo-4/issues/135)).

## Por que assim

- **Uma aplicação só para o estudante:** mapa, RU, grade e o Milton já moravam no FcteMapping. Um segundo front duplicaria telas e dividiria o uso.
- **O RUmo continua sendo o cérebro:** o FcteMapping não reimplementa regra nenhuma. Ele chama as rotas determinísticas do RUmo por uma ponte no próprio back-end e o chat do Milton consulta `POST /perguntar` com `?trace=true`.
- **LGPD (`RN-05`):** o token do RUmo fica só no servidor do FcteMapping. O navegador nunca fala direto com o RUmo e só manda códigos de disciplina e turma.

## Como as peças se ligam

| Camada | Onde | O que faz |
|---|---|---|
| Ponte HTTP | `backend/rumo.py` (FcteMapping) | `/api/rumo/{rota}` com lista fechada: `GET grafo, turmas, privacidade/documento, saude, calendario, precos` e `POST grafo/progresso, proativo, minha-semana`. Limite de 20 KB por corpo, rate limit próprio, `Cache-Control: no-store`, `5xx` do RUmo vira `503` honesto |
| Chat | `backend/consultas_rag.py` + `campus/chat.tsx` | `POST /perguntar?trace=true`; o trace resumido aparece em "Como cheguei nisso" (agentes, ferramentas, validação) |
| Cliente | `frontend/src/shared/rumo.ts` | `rumoGet`/`rumoPost` com prazo de 20 s e mensagens de erro para rede, `429` e falha do servidor |

## Critérios de aceite × o que existe

### #131 · Scaffold

| Critério | Estado |
|---|---|
| `npm run dev` e `npm run build` sem erros | ✅ `frontend/` do FcteMapping |
| Navegação entre abas em 390 px e 1280 px | ✅ abas Mapa, Milton, RU, Grade e Perfil; o Fluxograma abre por Perfil (`?tela=fluxo`). Verificado em 375 px |
| Cliente HTTP com erro de rede, `401`, `422` e timeout | ✅ `shared/rumo.ts` (`ErroRumo`) e estados de erro nas telas |
| Integração em produção apontando para a API (`https://rumo-api-fcte.chilecentral.cloudapp.azure.com`) | ✅ #135 (`RUMO_API_URL` + `RUMO_API_TOKEN`) |

### #132 · Startup, Perfil, Personas e Saúde

| Critério | Estado |
|---|---|
| Primeiro acesso com *Pular* | ✅ `telas/Abertura.tsx` ("Pular e ir pro mapa"), nenhuma aba bloqueada |
| Aviso de privacidade acima do seletor de PDF | ✅ `telas/Grade.tsx`. O texto é o do próprio portal, porque o comprovante é lido pelo FcteMapping, não pelo RUmo |
| 3 personas e modo anônimo atualizam tudo na hora | ✅ `app/personas.ts` + grupo "Demonstração" em Perfil (#125) |
| *Apagar tudo* limpa o `localStorage` | ✅ `telas/Perfil.tsx` (todas as chaves `fcte-*`) |
| `/perfil` mostra `GET /saude` real | ✅ Perfil → Demonstração |

### #133 e #65 · Início proativo e Chat do Milton

| Critério | Estado |
|---|---|
| Cartão proativo (`POST /proativo`) dispensável, sem voltar no mesmo dia | ✅ `app/proativo.ts` + `telas/MapaExtras.tsx` e `telas/MiltonTela.tsx` ("Agora não") |
| 11h40 no campus mostra o cartão do almoço | ✅ regra do RUmo (`/proativo`), exibida no mapa e no Milton |
| Sem perfil e sem GPS, nada quebra | ✅ sem dados, `cartao: null` e nenhuma tela muda |
| Nenhum cartão sem fonte | ✅ a fonte aparece por extenso abaixo do cartão |
| Perguntar na Home continua no chat | ✅ `perguntarAoMilton` |
| Citações `[n]` com documento, órgão, página e link | ✅ chat do campus |
| Toggle de `Trace` real | ✅ "Como cheguei nisso" (Orquestrador, ferramentas, Validador) |
| Recusa (`encontrou_base: false`) e falha de rede distintas | ✅ |

### #58 e #63 · RU Gama e bandeja Monta-Prato

| Critério | Estado |
|---|---|
| Compartimentos reais do cardápio do dia | ✅ `telas/Ru.tsx` + `ru/prato.ts` (dados de `GET /cardapio`) |
| Montagem manual respeitando o limite de cada compartimento | ✅ "Montar do meu jeito": um item por compartimento e até 2 extras |
| "Milton, monta um prato vegano" com fonte | ✅ Agente RU via `/perguntar`; a entrevista do RU monta o prato vegano no aparelho |
| Restrição não atendível → recusa honesta | ✅ caloria não existe na base e não é oferecida; itens com alergênico marcado ganham etiqueta "tem X" e o aviso de que vegetariano ≠ sem lactose/glúten |
| Funciona no celular / leitor de tela lê o prato | ✅ o cartão anuncia o prato compartimento por compartimento |
| Item sem desenho cai no padrão forma + cor | ✅ `desenharPrato` |

### #59 e #64 · Minha Semana

| Critério | Estado |
|---|---|
| Upload devolve as disciplinas | ✅ leitura efêmera do comprovante em `telas/Grade.tsx` |
| Escolhendo um dia, aulas com horário e sala | ✅ semana `Seg`–`Sáb` |
| Salas abrem no mapa do portal | ✅ a sala vira ponto no mapa com rota pronta |
| Horário de saída diz de onde conta | ✅ alertas de `POST /minha-semana` (intervalos curtos, janelas do RU, feriados) |

### #134 · Fluxograma e Oferta 2026.2

| Critério | Estado |
|---|---|
| 5 cursos e 8 currículos via `GET /grafo` | ✅ `telas/Fluxo.tsx` |
| Modo explorador recalcula ao marcar cursadas | ✅ "Já cursei" + `POST /grafo/progresso` |
| Só com comprovante: destaca *Cursando* e *O que destrava* | ✅ filtros Cursando e Liberadas, sem presumir aprovações |
| Folha com pré-requisitos (`OU`, incertas), dependentes e turmas 2026.2 com sala | ✅ incertas pedem "confirme no SIGAA" |

O tool calling estruturado do `grafo_fluxo` ([#110](https://github.com/maykonjuso/residencia-grupo-4/issues/110)) também aceita a lista vinda da interface em `contexto.aprovadas`.

??? abstract "Histórico de revisão"

    | Data | Versão | Descrição | Autor |
    | :---: | :---: | --- | --- |
    | 07/12/2026 | 1.0 | Decisão do E8 (FcteMapping como front-end) e mapa dos critérios de aceite das issues #58, #59, #63, #64, #65 e #131 a #134 | Grupo 04 |
    | 07/12/2026 | 1.1 | Atualização do status após merge de `Muniz2811/FcteMapping#6` e validação ponta a ponta contra a API em produção na VM Azure (#135) | Grupo 04 |
