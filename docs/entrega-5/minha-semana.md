# Minha Semana (#59)

A funcionalidade **Minha Semana** conecta o comprovante de matrícula do estudante ([`#60`](privacidade-documentos.md)), a oferta pública de turmas da FCTE ([`#56`](../entrega-2/coleta-sigaa.md)) e o calendário acadêmico oficial da UnB (`#57`) aos horários do Restaurante Universitário (`F03`), entregando uma grade semanal interativa com alertas proativos e ganchos plugáveis para o mapa do [Grupo 09](../visao/escopo-grupos.md).

---

## 1. Fluxo de ponta a ponta

1. **Upload sob regras de privacidade (`#60`):** o estudante envia o Comprovante ou Atestado de Matrícula do SIGAA em memória (`POST /privacidade/extrair`), retendo exclusivamente `codigo`, `turma`, `horario` e `sala` no `localStorage` do navegador (`rumo-perfil.js`) e bloqueando histórico escolar e envio a LLMs externos.
2. **Decodificação e hidratação (`#56`):** os códigos de horário do SIGAA (ex.: `35T23`, `24M5 24T1`) são convertidos em faixas horárias contínuas; quando o usuário informa apenas código e turma, `minha_semana.coletar_aulas_dia()` hidrata horários e salas localmente a partir de `fcte_2026-2.json`.
3. **Grade semanal com dia sem aula explícito:** a visualização semanal (`montarMinhaSemana()` no navegador, `POST /minha-semana` na API e `minha_agenda()` no `Agente Fluxo`) exibe abas de **segunda-feira a sábado**. Quando um dia não tem aulas (ou cai em feriado/recesso), o sistema informa explicitamente **dia sem aula** (`dia_sem_aula = true`), em vez de devolver lista vazia ambígua ou recusa de ausência de base.
4. **Contrato espacial plugável (Grupo 09):** cada aula expõe ganchos (`resolverSala` / `calcularRota` em JS e `resolvedor_sala` / `calculador_rota` em Python) para receber o hash de mapa, prédio, coordenadas e tempo de caminhada sem que o Grupo 04 invente valores não verificados.

---

## 2. Alertas proativos (*AI-first*)

Além de listar horários e salas, `gerar_insights_dia()` e `analisarDia()` cruzam fontes oficiais para antecipar situações práticas:

| Tipo de alerta | Fontes cruzadas | Comportamento |
|---|---|---|
| **Feriado, recesso ou ponto facultativo** (`#57`) | Perfil + `calendario.py` (`F57` / `F29` / `F58`) | Feriados e dias fora do período de aulas bloqueiam a agenda do dia (`dia_sem_aula = true`); pontos facultativos mantêm a programação com aviso para confirmar com o docente/unidade. |
| **Janela livre × RU Gama** (`F03`) | Perfil + `F03` (`11h às 14h30`, etc.) | Entre segunda e sexta-feira (exceto feriados), janelas de pelo menos `45 min` com sobreposição mínima de `20 min` no horário do RU Gama geram sugestão contextualizada (Café `7h às 9h30`, Almoço `11h às 14h30`, Jantar `17h às 19h30`). |
| **Intervalo apertado entre aulas** | Perfil + mapa de prédios (Grupo 09) | Intervalos de `0` a `15 min` entre aulas em prédios diferentes disparam alerta de deslocamento apertado. Sem mapeamento conectado, o alerta sinaliza honestamente que a confirmação de prédio depende do Grupo 09; em prédio idêntico confirmado, o alerta é suprimido. |
| **Horário conservador de saída** | Perfil + motor de rotas (Grupo 09) | Calcula `horario_saida = inicio_aula - (ceil(tempo_caminhada_min) + margem)` somente quando `calcularRota` / `calculador_rota` retorna o tempo real de caminhada. |

### Regra conservadora para o horário de chegada

- **Nunca estimar caminhada por conta própria:** enquanto o motor de rotas do Grupo 09 não estiver injetado, o RUmo **não** exibe minutos ou horário sugerido de saída.
- **Origem explícita:** sem origem informada pelo usuário, o cálculo assume a **`portaria`** e declara essa suposição na resposta (`suposicao_origem`).
- **Arredondamento a favor do estudante:** frações de caminhada são arredondadas para cima (`ceil`) e somadas à margem padrão de `4 min` (por exemplo: primeira aula às `10h` com `6 min` da portaria → saída às `9h50`).

---

## 3. Contrato plugável com o mapa do Grupo 09

O portal do Grupo 09 (`FcteMapping`) resolve sala para coordenada/rota (por exemplo, hashes do tipo `/#ued/T-004`). Como a [oferta pública do SIGAA](../entrega-2/coleta-sigaa.md) não publica o campo `predio` nem um dicionário público entre os rótulos de sala da FCTE e os hashes do mapa interativo, o Grupo 04 define um adaptador desacoplado:

```javascript
const semana = montarMinhaSemana(container, {
  resolverSala: (salaSigaa) => ({
    predio: "UED",
    hashMapa: "ued/T-004",   // ou urlMapa completa
    coordenada: [-15.989, -48.044],
  }),
  calcularRota: (origem, primeiraAula) => ({
    origem,                  // padrão: "portaria"
    tempoCaminhadaMin: 6,
  }),
});
```

Na extração da oferta FCTE `2026.2` (`fcte_2026-2.json`), aparecem grupos heterogêneos de rótulos brutos de sala no SIGAA (`I1`–`I10`, `S1`–`S10`, `AUDITÓRIO`, `MULTIUSO`, `CONTAINER 02`, `SALA 302 LDTEA`, `SALA 303 LDTEA`, `MOCAP`, laboratórios específicos como `LAB NIT`, `LAB ELETRICIDADE`, `LAB TERMODINÂMICA` e ofertas pontuais fora da FCTE, como `Campus Darcy Ribeiro` e `FT - UnB`). Todos ficam prontos para receber o provedor oficial assim que o contrato de mapeamento for publicado.

---

## 4. Critérios de aceite e estado atual (`#59`)

| Critério da issue `#59` | Estado | Como funciona hoje |
|---|---|---|
| Upload devolve a lista correta de disciplinas | **Atendido** | Parser efêmero em `POST /privacidade/extrair` (`4` campos, SIGAA + fallback local). |
| Escolhendo um dia, aparecem as aulas com horário e sala | **Atendido** | Abas `Seg`–`Sáb` em `montarMinhaSemana()`, `POST /minha-semana` e `minha_agenda()`. |
| Dia sem aula aparece como dia sem aula, não vazio ambíguo | **Atendido** | `dia_sem_aula = true` com mensagem explícita no chat, API e navegador. |
| Alertas proativos (feriado `#57`, janela RU `F03`, intervalo curto) | **Atendido** | Calculados de forma determinística e validados com `valores_sem_fonte == []`. |
| Salas abrem no mapa do portal (`/#...`) | **Pronto por adaptador** | Renderiza link direto quando `resolverSala` retorna `urlMapa` / `hashMapa`; aguarda dicionário do Grupo 09. |
| Horário de saída declara de onde está contando | **Pronto por adaptador** | Declara origem (`portaria` por padrão) e arredonda a favor quando `calcularRota` é conectado. |

<p class="legenda">Tabela 1. Diagnóstico transparente de entrega da funcionalidade Minha Semana (#59).</p>

---

??? abstract "Histórico de revisão"

    | Data | Versão | Descrição | Autor |
    | :---: | :---: | --- | --- |
    | 02/12/2026 | 1.0 | Documentação da funcionalidade Minha Semana (#59), alertas AI-first e contrato plugável do Grupo 09 | Grupo 04 |
