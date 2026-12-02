// Critérios de aceite da issue #66 no módulo do navegador.
// Rodar:  cd rag && node --test web/
import { test } from "node:test";
import assert from "node:assert/strict";
import * as perfil from "./rumo-perfil.js";

function memoria() {
  const m = new Map();
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k),
    dump: () => [...m.values()].join(""),
  };
}

const fonte = { doc_id: "F04", pagina: 1, chunk_id: "F04-0002" };
const TABELA = {
  grupos: {
    I: { cafe: { valor: 0, fonte }, almoco: { valor: 0, fonte }, jantar: { valor: 0, fonte } },
    II: { cafe: { valor: 2, fonte }, almoco: { valor: 4.5, fonte }, jantar: { valor: 4.5, fonte } },
    III: { cafe: { valor: 7.05, fonte }, almoco: { valor: 15.2, fonte }, jantar: { valor: 15.2, fonte } },
    IV: { cafe: { valor: 1.5, fonte }, almoco: { valor: 2.5, fonte }, jantar: { valor: 2.5, fonte } },
  },
};

const CARDAPIO = {
  unidade: "gama", data: "2026-11-09", refeicao: "almoco",
  compartimentos: [
    { slot: "salada", titulo: "Salada", max: 2, opcoes: [
      { id: "alface-roxa", nome: "Alface roxa", trilha: "todas" },
      { id: "caponata", nome: "Caponata de berinjela", trilha: "todas" }] },
    { slot: "principal", titulo: "Prato principal", max: 1, opcoes: [
      { id: "carne", nome: "Carne ao molho de vinho", trilha: "padrao" },
      { id: "berinjela", nome: "Berinjela recheada", trilha: "ovolacto" },
      { id: "soja", nome: "Soja refogada com legumes", trilha: "vegano" }] },
  ],
  fonte: { doc_id: "F09", pagina: 2 },
};

test("com Grupo II salvo, 'quanto custa o almoço?' responde R$ 4,50 e diz o grupo", () => {
  const s = memoria();
  perfil.salvar({ grupo: "II" }, s);
  const r = perfil.respostaDePreco(perfil.carregar(s), TABELA, "quanto custa o almoço?");
  assert.match(r.texto, /R\$ 4,50/);
  assert.match(r.texto, /Grupo II/);
  assert.match(r.texto, /\[F04, p\. 1\]/); // continua citando a fonte (RF03)
  assert.equal(r.itens.length, 1);
  assert.doesNotMatch(r.texto, /15,20|2,50/); // não devolve a tabela dos outros grupos
});

test("preço sem refeição na pergunta devolve as três do grupo, só do grupo", () => {
  const r = perfil.respostaDePreco({ grupo: "III" }, TABELA, "qual o preço do RU?");
  assert.equal(r.itens.length, 3);
  assert.match(r.texto, /Café da manhã: R\$ 7,05 · Almoço: R\$ 15,20 · Jantar: R\$ 15,20/);
});

test("Grupo I aparece como gratuito", () => {
  const r = perfil.respostaDePreco({ grupo: "I" }, TABELA, "quanto pago no jantar?");
  assert.match(r.texto, /Jantar: gratuito — valor do Grupo I/);
});

test("sem grupo, ou pergunta que não é de preço, vale a resposta genérica", () => {
  assert.equal(perfil.respostaDePreco({}, TABELA, "quanto custa o almoço?"), null);
  assert.equal(perfil.respostaDePreco({ grupo: "II" }, TABELA, "qual o cardápio de hoje?"), null);
});

test("com trilha vegana, o cardápio destaca a opção vegana e a põe primeiro", () => {
  const c = perfil.ordenarCardapio(CARDAPIO, "vegano");
  const principal = c.compartimentos[1].opcoes;
  assert.equal(principal[0].id, "soja");
  assert.equal(principal[0].destaque, true);
  assert.equal(principal.filter((o) => o.destaque).length, 1);
  assert.ok(c.compartimentos[0].opcoes.every((o) => !o.destaque)); // salada é de todas: nada a destacar
  assert.equal(CARDAPIO.compartimentos[1].opcoes[0].id, "carne"); // não altera o original
});

test("apagar o perfil devolve o comportamento genérico", () => {
  const s = memoria();
  perfil.salvar({ grupo: "II", trilha: "vegano", curso: "Engenharia de Software", semestre: 5 }, s);
  perfil.apagar(s);
  assert.deepEqual(perfil.carregar(s), {});
  assert.equal(perfil.respostaDePreco(perfil.carregar(s), TABELA, "quanto custa o almoço?"), null);
  assert.deepEqual(perfil.ordenarCardapio(CARDAPIO, perfil.carregar(s).trilha), CARDAPIO);
});

test("nada do perfil vai para o servidor", async () => {
  const s = memoria();
  perfil.salvar({ grupo: "II", trilha: "vegano", curso: "Engenharia de Software", semestre: 5 }, s);
  const enviados = [];
  const fetchFalso = async (url, opcoes = {}) => {
    enviados.push(String(url) + " " + (opcoes.body || "") + " " + JSON.stringify(opcoes.headers || {}));
    const corpo = String(url).includes("/precos") ? TABELA : String(url).includes("/cardapio") ? CARDAPIO : { resposta: "ok", fontes: [] };
    return { ok: true, status: 200, json: async () => corpo };
  };
  const api = perfil.criarCliente({ base: "https://rumo.exemplo", fetch: fetchFalso });
  await api.perguntar("quanto custa o almoço?", { data: "2026-11-09" });
  await api.precos();
  await api.cardapio("2026-11-09", "almoco");

  assert.equal(enviados.length, 3);
  const tudo = enviados.join("\n");
  for (const proibido of ["Grupo II", '"II"', "grupo", "vegano", "trilha", "Engenharia de Software", "curso", "semestre"]) {
    assert.ok(!tudo.includes(proibido), `vazou "${proibido}" para o servidor:\n${tudo}`);
  }
  assert.deepEqual(perfil.corpoDaPergunta("x", { data: "2026-11-09" }), { pergunta: "x", contexto: { campus: "gama", data: "2026-11-09" } });
});

test("valores inválidos ou storage corrompido não quebram", () => {
  const s = memoria();
  perfil.salvar({ grupo: "V", trilha: "carnivoro", semestre: 99, curso: "" }, s);
  assert.deepEqual(perfil.carregar(s), {});
  s.setItem(perfil.CHAVE, "{isso não é json");
  assert.deepEqual(perfil.carregar(s), {});
  assert.equal(perfil.validar("grupo", "grupo ii"), "II");
});

test("recusar a oferta faz o Milton não perguntar de novo", () => {
  const s = memoria();
  assert.equal(perfil.deveOferecer(perfil.carregar(s), "grupo"), true);
  perfil.salvar({ recusou: ["grupo"] }, s);
  assert.equal(perfil.deveOferecer(perfil.carregar(s), "grupo"), false);
  perfil.salvar({ grupo: "IV" }, s);
  assert.equal(perfil.deveOferecer(perfil.carregar(s), "grupo"), false);
});

test("detecção de pergunta de preço e de refeição", () => {
  for (const p of ["quanto custa o almoço?", "qual o preço do café?", "valor do jantar", "Quanto é o RU?"]) {
    assert.ok(perfil.ehPerguntaDePreco(p), p);
  }
  assert.ok(!perfil.ehPerguntaDePreco("qual o cardápio de hoje?"));
  assert.equal(perfil.refeicaoDaPergunta("preço do CAFÉ da manhã"), "cafe");
  assert.equal(perfil.refeicaoDaPergunta("e a janta?"), "jantar");
});

test("disciplinas do comprovante SIGAA mantêm só os 4 campos permitidos (#59)", () => {
  const s = memoria();
  perfil.salvar({
    disciplinas: [
      {
        codigo: "fga0160",
        turma: "01",
        horario: "24M5 24T1",
        sala: "FCTE - I9",
        nome: "Estudante Ficticio",
        cpf: "123.456.789-00",
      },
      { codigo: "invalido", turma: "01", horario: "35M12", sala: "I10" },
      { codigo: "IF0123", turma: "A", horario: "24M12", sala: "S1" },
      { codigo: "FGA0314A", turma: "02", horario: "35T23", sala: "I6" },
    ],
  }, s);
  const salvo = perfil.carregar(s);
  assert.deepEqual(salvo.disciplinas, [
    { codigo: "FGA0160", turma: "01", horario: "24M5 24T1", sala: "FCTE - I9" },
    { codigo: "IF0123", turma: "A", horario: "24M12", sala: "S1" },
    { codigo: "FGA0314A", turma: "02", horario: "35T23", sala: "I6" },
  ]);
  assert.ok(!s.dump().includes("123.456.789-00"));
  assert.ok(!s.dump().includes("Estudante Ficticio"));
});

test("corpoDaPergunta só inclui disciplinas (4 campos) quando explicitamente informado para agenda", () => {
  assert.ok(perfil.ehPerguntaDeAgenda("Quais são minhas aulas de segunda-feira?"));
  assert.ok(!perfil.ehPerguntaDeAgenda("quanto custa o almoço?"));

  const corpo = perfil.corpoDaPergunta("Quais são minhas aulas de segunda-feira?", {
    data: "2026-11-30",
    grupo: "II",
    curso: "Engenharia de Software",
    disciplinas: [
      { codigo: "FGA0160", turma: "01", horario: "24M5 24T1", sala: "FCTE - I9", cpf: "000.000.000-00" },
    ],
  });
  assert.deepEqual(corpo, {
    pergunta: "Quais são minhas aulas de segunda-feira?",
    contexto: {
      campus: "gama",
      data: "2026-11-30",
      perfil: {
        disciplinas: [{ codigo: "FGA0160", turma: "01", horario: "24M5 24T1", sala: "FCTE - I9" }],
      },
    },
  });
});

test("cliente desembrulha GET /cardapio da API multiagente e chama /privacidade/extrair", async () => {
  const chamadas = [];
  const fetchFalso = async (url, opcoes = {}) => {
    chamadas.push({ url: String(url), method: opcoes.method || "GET", headers: opcoes.headers || {} });
    if (String(url).includes("/cardapio")) {
      return { ok: true, status: 200, json: async () => ({ sucesso: true, recusado: false, dados: { cardapios: [CARDAPIO] } }) };
    }
    if (String(url).includes("/privacidade/extrair")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          sucesso: true,
          recusado: false,
          disciplinas: [{ codigo: "FGA0314", turma: "01", horario: "35M12", sala: "FCTE - I10" }],
          persistido_em_servidor: false,
        }),
      };
    }
    return { ok: true, status: 200, json: async () => ({ aviso_antes_upload: "Aviso LGPD" }) };
  };
  const api = perfil.criarCliente({ base: "https://rumo.exemplo", fetch: fetchFalso });
  const card = await api.cardapio("2026-11-09", "almoco");
  assert.equal(card.fonte.doc_id, "F09");
  const pol = await api.politicaPrivacidade();
  assert.equal(pol.aviso_antes_upload, "Aviso LGPD");
  const ext = await api.extrairComprovante(new Uint8Array([37, 80, 68, 70]));
  assert.equal(ext.disciplinas[0].codigo, "FGA0314");
  assert.equal(chamadas[2].method, "POST");
  assert.equal(chamadas[2].headers["Content-Type"], "application/pdf");
});

test("decodificarHorarioSigaa e calcularHorarioSaida preservam regra conservadora (#59)", () => {
  const slots = perfil.decodificarHorarioSigaa("24M5 24T1");
  assert.deepEqual(
    slots.map((s) => ({ dia: s.dia, horario: s.horario })),
    [
      { dia: "segunda-feira", horario: "12:00-13:50" },
      { dia: "quarta-feira", horario: "12:00-13:50" },
    ],
  );
  assert.equal(perfil.calcularHorarioSaida(600, null), null);
  assert.equal(perfil.calcularHorarioSaida(600, -1), null);
  const saida = perfil.calcularHorarioSaida(600, 5.2, { margemMin: 4 });
  assert.equal(saida.tempoCaminhadaMin, 6);
  assert.equal(saida.horarioSaida, "09:50");
  assert.equal(saida.horarioSaidaBr, "9h50");
  assert.equal(saida.origem, "portaria");
  assert.ok(saida.arredondadoAFavor);
});

test("analisarDia e montarSemanaLocal tratam dia sem aula, feriado, RU Gama e contrato Grupo 09", () => {
  const semana = perfil.montarSemanaLocal(
    [
      { codigo: "FGA0158", turma: "01", horario: "4M12 4M5 4T1", sala: "I9" },
      { codigo: "FGA0160", turma: "01", horario: "5M12", sala: "I10" },
      { codigo: "MAT0025", turma: "01", horario: "5M34", sala: "S1" },
    ],
    {
      resolverSala: (sala) => (
        sala === "I10"
          ? { predio: "UAC", hashMapa: "uac/I10" }
          : (sala === "S1" ? { predio: "UED", urlMapa: "/#ued/S1" } : null)
      ),
      calcularRota: () => 6,
    },
  );
  assert.equal(semana.temPerfil, true);
  const porDia = Object.fromEntries(semana.dias.map((d) => [d.dia, d]));
  assert.equal(porDia["quarta-feira"].janelasRu[0].refeicao, "almoco");
  assert.equal(porDia["quinta-feira"].intervalosApertados[0].prediosDistintos, true);
  assert.equal(porDia["quinta-feira"].saidaRecomendada.horarioSaida, "07:50");
  assert.equal(porDia["quinta-feira"].aulas[1].mapa.urlMapa, "/#ued/S1");
  assert.equal(porDia["sexta-feira"].diaSemAula, true);
  assert.match(porDia["sexta-feira"].mensagemDiaSemAula, /sem aulas/i);

  const feriado = perfil.analisarDia(
    "sexta-feira",
    [{ codigo: "FGA0158", horario: "08:00-09:50", sala: "I9" }],
    { calendario: { status: "feriado", data_br: "20/11/2026", dia_semana: "sexta-feira", bloqueia_agenda: true, feriado: { nome: "Consciência Negra" } } },
  );
  assert.equal(feriado.bloqueadoPorCalendario, true);
  assert.equal(feriado.insights[0].tipo, "feriado_sem_aula");
});

test("cliente envia POST /minha-semana apenas com disciplinas sanitizadas e consulta /calendario", async () => {
  const chamadas = [];
  const api = perfil.criarCliente({
    base: "https://rumo.exemplo",
    fetch: async (url, opcoes = {}) => {
      chamadas.push({ url: String(url), method: opcoes.method || "GET", body: opcoes.body ? JSON.parse(opcoes.body) : null });
      return { ok: true, status: 200, json: async () => ({ dias: [], persistido_em_servidor: false }) };
    },
  });
  await api.calendario("2026-11-20");
  await api.minhaSemana([{ codigo: "MAT0025", turma: "01", horario: "24M12", sala: "I1", cpf: "000" }], { data: "2026-11-20" });
  assert.equal(chamadas[0].url, "https://rumo.exemplo/calendario?data=2026-11-20");
  assert.equal(chamadas[1].method, "POST");
  assert.deepEqual(chamadas[1].body.perfil.disciplinas, [{ codigo: "MAT0025", turma: "01", horario: "24M12", sala: "I1" }]);
});

test("extrator client-side SIGAA detecta PII, filtra deferidas e recusa histórico (#60)", () => {
  assert.equal(perfil.contemPiiProibido("123.456.789-00"), true);
  assert.equal(perfil.contemPiiProibido("99/9999999"), true);
  assert.equal(perfil.contemPiiProibido("FCTE - I9"), false);

  const textoComprovante = [
    "Portal Discente",
    "U NIVERSIDADE DE B RASÍLIA",
    "C OMPROVANTE DE S OLICITAÇÃO DE M ATRÍCULA N° 999999",
    "Matrícula: 99/9999999",
    "Discente: ESTUDANTE FICTICIO",
    "T URMAS SELECIONADAS",
    "Componente Curricular Turma Local Situação",
    "FGA0211 - REDES - 60h Turma 01 FCTE - MOCAP INDEFERIDA",
    "FGA0210 - PARADIGMAS - 60h Turma 01 FCTE - S4 DEFERIDA",
    "FGA0160 - MÉTODOS - 60h Turma 01 FCTE - I9 DEFERIDA",
    "Horários Seg Ter Qua Qui Sex Sáb",
    "12:00 - 12:55 FGA0160 --- FGA0160 --- --- ---",
    "12:55 - 13:50 FGA0160 --- FGA0160 --- --- ---",
    "16:00 - 16:55 --- FGA0210 --- FGA0210 --- ---",
    "16:55 - 17:50 --- FGA0210 --- FGA0210 --- ---",
    "Código de Verificação: abcdef1234",
  ].join("\n");

  assert.equal(perfil.detectarTipoDocumento(textoComprovante), "comprovante_matricula");
  const resComp = perfil.processarTextoComprovante(textoComprovante);
  assert.equal(resComp.sucesso, true);
  assert.equal(resComp.recusado, false);
  assert.equal(resComp.processado_no_navegador, true);
  assert.equal(resComp.persistido_em_servidor, false);
  assert.equal(resComp.enviado_llm_externo, false);
  assert.deepEqual(resComp.disciplinas, [
    { codigo: "FGA0210", turma: "01", horario: "35T45", sala: "FCTE - S4" },
    { codigo: "FGA0160", turma: "01", horario: "24M5 24T1", sala: "FCTE - I9" },
  ]);

  const textoHistorico = [
    "HISTÓRICO ESCOLAR - GRADUAÇÃO",
    "Índice de Rendimento Acadêmico (IRA): 4.25",
    "Componente Curricular Menção Situação",
    "FGA0158 APROVADO SS",
  ].join("\n");
  assert.equal(perfil.detectarTipoDocumento(textoHistorico), "historico_escolar");
  const resHist = perfil.processarTextoComprovante(textoHistorico);
  assert.equal(resHist.sucesso, false);
  assert.equal(resHist.recusado, true);
  assert.equal(resHist.motivo, "historico_escolar_nao_suportado");
  assert.deepEqual(resHist.disciplinas, []);
});
