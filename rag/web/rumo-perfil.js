/* Perfil leve no navegador do RUmo (issue #66 · RF01, RF02 · RNF06).

   Quatro campos — trilha alimentar, grupo de subsídio, curso e semestre — guardados no
   localStorage da própria pessoa. Nada do perfil vai para o servidor: o servidor devolve
   dados iguais para todo mundo (tabela de preços, cardápio) e é aqui, no navegador, que a
   resposta vira "a sua".

   Uso no chat (Milton / portal do Grupo 09):

     import * as perfil from "./rumo-perfil.js";
     const api = perfil.criarCliente({ base: "https://<rumo-api>" });
     const r = await api.perguntar("quanto custa o almoço?");
     const minha = perfil.respostaDePreco(perfil.carregar(), await api.precos(), "quanto custa o almoço?");
     // minha?.texto -> "Almoço: R$ 4,50 — valor do Grupo II, o grupo salvo no seu perfil. [F04, p. 1]"

   Sem dependências e sem build: é um módulo ES que roda direto no navegador e no Node (testes).
*/

export const CHAVE = "rumo.perfil.v1";
export const EVENTO = "rumo:perfil";

export const TRILHAS = {
  padrao: "Padrão",
  ovolacto: "Ovolactovegetariano",
  vegano: "Vegetariano estrito",
};
export const GRUPOS = { I: "Grupo I", II: "Grupo II", III: "Grupo III", IV: "Grupo IV" };
export const CAMPOS_DISCIPLINA = ["codigo", "turma", "horario", "sala"];
export const CAMPOS = ["trilha", "grupo", "curso", "semestre", "disciplinas"];
export const DIAS_SEMANA = [
  "segunda-feira",
  "terça-feira",
  "quarta-feira",
  "quinta-feira",
  "sexta-feira",
  "sábado",
];
export const HORARIOS_RU_GAMA = [
  { chave: "cafe", rotulo: "Café da manhã", inicioMin: 7 * 60, fimMin: 9 * 60 + 30, rotuloOficial: "7h às 9h30", fonte: "F03" },
  { chave: "almoco", rotulo: "Almoço", inicioMin: 11 * 60, fimMin: 14 * 60 + 30, rotuloOficial: "11h às 14h30", fonte: "F03" },
  { chave: "jantar", rotulo: "Jantar", inicioMin: 17 * 60, fimMin: 19 * 60 + 30, rotuloOficial: "17h às 19h30", fonte: "F03" },
];
const DIAS_ABREV = {
  "segunda-feira": "Seg",
  "terça-feira": "Ter",
  "quarta-feira": "Qua",
  "quinta-feira": "Qui",
  "sexta-feira": "Sex",
  "sábado": "Sáb",
};
const REFEICAO_NOME = { cafe: "Café da manhã", almoco: "Almoço", jantar: "Jantar" };

/** Detecta indícios de CPF, matrícula UnB, e-mail ou rótulos sensíveis de PII (#60). */
export function contemPiiProibido(texto) {
  if (!texto) return false;
  const bruto = String(texto);
  const norm = sem_acento(bruto).replace(/\s+/g, " ").trim();
  return Boolean(
    /\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b/.test(bruto)
    || /\b\d{2}\/\d{7}\b|\b\d{9}\b/.test(bruto)
    || /\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b/i.test(bruto)
    || /\b(?:cpf|rg|ira|mencao|mencoes|reprovacao|reprovacoes|nome\s+completo|historico\s+escolar|nota\s+final|matricula\s*:)\b/i.test(norm)
  );
}

/** Sanitiza um registro de disciplina para manter apenas os 4 campos permitidos (#59). */
export function validarDisciplina(item) {
  if (!item || typeof item !== "object") return null;
  const codigo = String(item.codigo || "").replace(/\s+/g, " ").trim().toUpperCase().slice(0, 16);
  if (!codigo || contemPiiProibido(codigo) || !/^[A-Z]{2,6}\d{3,4}[A-Z]?$/.test(codigo)) return null;
  const limpar = (val, limite) => {
    const s = String(val || "").replace(/\s+/g, " ").trim().slice(0, limite);
    return contemPiiProibido(s) ? "" : s;
  };
  const turma = limpar(item.turma, 20);
  const horario = limpar(item.horario, 80);
  const sala = limpar(item.sala, 60);
  return { codigo, turma, horario, sala };
}

/* ------------------------------------------------------------------ armazenamento */

function armazenamento(storage) {
  if (storage) return storage;
  try {
    return globalThis.localStorage || null;
  } catch (_) {
    return null; // modo privado / iframe sem storage: o perfil só não persiste
  }
}

/** Normaliza um campo. Valor inválido vira null (e é descartado ao salvar). */
export function validar(campo, valor) {
  if (valor === undefined || valor === null || valor === "") return null;
  const v = String(valor).trim();
  if (campo === "trilha") return Object.prototype.hasOwnProperty.call(TRILHAS, v) ? v : null;
  if (campo === "grupo") {
    const g = v.toUpperCase().replace(/^GRUPO\s+/, "");
    return Object.prototype.hasOwnProperty.call(GRUPOS, g) ? g : null;
  }
  if (campo === "curso") return v.slice(0, 60) || null;
  if (campo === "semestre") {
    const n = parseInt(v, 10);
    return n >= 1 && n <= 12 ? n : null;
  }
  if (campo === "disciplinas") {
    if (!Array.isArray(valor)) return null;
    const limpas = [];
    const vistos = new Set();
    for (const item of valor) {
      const reg = validarDisciplina(item);
      if (!reg) continue;
      const chave = `${reg.codigo}|${reg.turma}|${reg.horario}|${reg.sala}`;
      if (!vistos.has(chave)) {
        vistos.add(chave);
        limpas.push(reg);
      }
    }
    return limpas.length ? limpas : null;
  }
  return null;
}

/** Perfil salvo, só com campos válidos. Sem perfil (ou storage indisponível) → {}. */
export function carregar(storage) {
  const s = armazenamento(storage);
  if (!s) return {};
  let bruto;
  try {
    bruto = JSON.parse(s.getItem(CHAVE) || "{}");
  } catch (_) {
    return {}; // conteúdo corrompido: comporta-se como sem perfil
  }
  const perfil = {};
  for (const campo of CAMPOS) {
    const v = validar(campo, bruto[campo]);
    if (v !== null) perfil[campo] = v;
  }
  if (Array.isArray(bruto.recusou)) perfil.recusou = bruto.recusou.filter((c) => CAMPOS.includes(c));
  return perfil;
}

function avisar(perfil) {
  try {
    if (typeof globalThis.dispatchEvent === "function" && typeof CustomEvent === "function") {
      globalThis.dispatchEvent(new CustomEvent(EVENTO, { detail: perfil }));
    }
  } catch (_) { /* ambiente sem eventos (Node): ignora */ }
}

/** Mescla e salva. Campo com valor vazio/null é removido. Devolve o perfil resultante. */
export function salvar(parcial, storage) {
  const s = armazenamento(storage);
  const perfil = { ...carregar(s) };
  for (const campo of CAMPOS) {
    if (!(campo in parcial)) continue;
    const v = validar(campo, parcial[campo]);
    if (v === null) delete perfil[campo];
    else perfil[campo] = v;
  }
  if (Array.isArray(parcial.recusou)) perfil.recusou = [...new Set([...(perfil.recusou || []), ...parcial.recusou])];
  if (s) s.setItem(CHAVE, JSON.stringify(perfil));
  avisar(perfil);
  return perfil;
}

/** Apaga tudo: o sistema volta ao comportamento genérico. */
export function apagar(storage) {
  const s = armazenamento(storage);
  if (s) s.removeItem(CHAVE);
  avisar({});
}

/** Deve o Milton oferecer guardar este campo? (não tem valor e a pessoa não recusou) */
export function deveOferecer(perfil, campo) {
  return !perfil[campo] && !(perfil.recusou || []).includes(campo);
}

/* ------------------------------------------------------------------ preço */

const sem_acento = (t) => String(t).normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

export function ehPerguntaDePreco(texto) {
  return /\b(quanto (custa|e|eh|fica|pago)|preco|precos|valor(es)?|custa|pagar|pago|tarifa)\b/.test(sem_acento(texto));
}

export function ehPerguntaDeAgenda(texto) {
  return /\b(minha agenda|minha semana|minhas? aulas?|agenda de aulas?|quais (sao )?(as )?minhas aulas)\b/.test(sem_acento(texto));
}

export function refeicaoDaPergunta(texto) {
  const t = sem_acento(texto);
  if (/\bcafe\b/.test(t)) return "cafe";
  if (/\balmoco\b/.test(t)) return "almoco";
  if (/\bjanta(r)?\b/.test(t)) return "jantar";
  return null;
}

export function formatarReais(valor) {
  return "R$ " + Number(valor).toFixed(2).replace(".", ",");
}

function citacao(fonte) {
  return fonte ? `[${fonte.doc_id}, p. ${fonte.pagina}]` : "";
}

/**
 * Resposta de preço personalizada, ou null quando deve valer a resposta genérica
 * (pergunta não é de preço, perfil sem grupo, ou grupo sem valor na base).
 * Sempre diz de qual grupo veio o número e cita a fonte.
 */
export function respostaDePreco(perfil, tabela, pergunta) {
  if (!perfil || !perfil.grupo || !ehPerguntaDePreco(pergunta)) return null;
  const doGrupo = tabela && tabela.grupos && tabela.grupos[perfil.grupo];
  if (!doGrupo) return null;
  const pedida = refeicaoDaPergunta(pergunta);
  const refeicoes = (pedida ? [pedida] : ["cafe", "almoco", "jantar"]).filter((r) => doGrupo[r]);
  if (!refeicoes.length) return null;

  const itens = refeicoes.map((r) => ({ refeicao: r, valor: doGrupo[r].valor, fonte: doGrupo[r].fonte }));
  const grupo = GRUPOS[perfil.grupo];
  const partes = itens.map((i) => `${REFEICAO_NOME[i.refeicao]}: ${i.valor === 0 ? "gratuito" : formatarReais(i.valor)}`);
  const fontes = [...new Set(itens.map((i) => citacao(i.fonte)))].join(" ");
  return {
    grupo: perfil.grupo,
    itens,
    texto: `${partes.join(" · ")} — valor do ${grupo}, o grupo salvo no seu perfil. ${fontes}`.trim(),
  };
}

/* ------------------------------------------------------------------ cardápio */

/**
 * Cópia do cardápio (JSON da #54) com a trilha da pessoa primeiro em cada compartimento
 * e marcada com destaque: true. Sem trilha no perfil → cópia sem mudança.
 */
export function ordenarCardapio(cardapio, trilha) {
  const copia = JSON.parse(JSON.stringify(cardapio));
  if (!trilha || !TRILHAS[trilha]) return copia;
  const peso = (o) => (o.trilha === trilha ? 0 : o.trilha === "todas" ? 1 : 2);
  for (const comp of copia.compartimentos || []) {
    const temTrilhas = comp.opcoes.some((o) => o.trilha !== "todas");
    comp.opcoes = comp.opcoes
      .map((o, i) => ({ o, i }))
      .sort((a, b) => peso(a.o) - peso(b.o) || a.i - b.i)
      .map(({ o }) => (temTrilhas && o.trilha === trilha ? { ...o, destaque: true } : o));
  }
  return copia;
}

/* ------------------------------------------------------------------ cliente da API */

/**
 * Corpo do POST /perguntar. Lista fechada de campos: grupo, trilha, curso e semestre nunca
 * entram aqui. Apenas quando ``disciplinas`` (4 campos permitidos da #59) é informado
 * explicitamente para consulta de agenda, ele é enviado sanitizado em ``contexto.perfil``.
 */
export function corpoDaPergunta(pergunta, { data, campus = "gama", disciplinas } = {}) {
  const contexto = { campus };
  if (data) contexto.data = data;
  const discsLimpas = validar("disciplinas", disciplinas);
  if (discsLimpas) contexto.perfil = { disciplinas: discsLimpas };
  return { pergunta: String(pergunta), contexto };
}

export function criarCliente({ base = "", token = "", fetch: f = globalThis.fetch } = {}) {
  const url = (caminho) => base.replace(/\/$/, "") + caminho;
  async function json(resp) {
    if (!resp.ok) throw new Error(`RUmo respondeu ${resp.status}`);
    return resp.json();
  }
  let precosCache = null;
  let politicaCache = null;
  return {
    perguntar(pergunta, contexto) {
      const headers = { "Content-Type": "application/json" };
      if (token) headers.Authorization = "Bearer " + token;
      return f(url("/perguntar"), {
        method: "POST",
        headers,
        body: JSON.stringify(corpoDaPergunta(pergunta, contexto)),
      }).then(json);
    },
    precos() {
      if (!precosCache) precosCache = f(url("/precos")).then(json).catch((e) => { precosCache = null; throw e; });
      return precosCache;
    },
    async cardapio(data, refeicao) {
      const q = new URLSearchParams({ data, refeicao });
      const bruto = await f(url("/cardapio?" + q)).then(json);
      if (bruto && Array.isArray(bruto.compartimentos)) return bruto;
      if (bruto && bruto.sucesso && bruto.dados && Array.isArray(bruto.dados.cardapios) && bruto.dados.cardapios.length) {
        return bruto.dados.cardapios[0];
      }
      throw new Error((bruto && bruto.motivo_recusa) || "Sem cardápio para essa data na base.");
    },
    politicaPrivacidade() {
      if (!politicaCache) {
        politicaCache = f(url("/privacidade/documento")).then(json).catch((e) => { politicaCache = null; throw e; });
      }
      return politicaCache;
    },
    calendario(data) {
      const q = data ? `?data=${encodeURIComponent(data)}` : "";
      return f(url("/calendario" + q)).then(json);
    },
    extrairComprovante(pdfBytesOuArquivo) {
      return f(url("/privacidade/extrair"), {
        method: "POST",
        headers: { "Content-Type": "application/pdf" },
        body: pdfBytesOuArquivo,
      }).then(json);
    },
    minhaSemana(disciplinas, { data, origem = "portaria", margemSegurancaMin = 4 } = {}) {
      const limpas = validar("disciplinas", disciplinas) || [];
      const corpo = {
        perfil: limpas.length ? { disciplinas: limpas } : {},
        origem,
        margem_seguranca_min: margemSegurancaMin,
      };
      if (data) corpo.data = data;
      return f(url("/minha-semana"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(corpo),
      }).then(json);
    },
  };
}

/* ------------------------------------------------------------------ links seguros */

/**
 * Só deixa passar link http(s) ou caminho do próprio site (/x, #x, ?x). Qualquer outro
 * esquema (javascript:, data:, vbscript:, file:...) vira null. URLs vindas da API, do LLM
 * ou do provedor de mapas do Grupo 09 passam por aqui antes de virar href (OWASP LLM05, #143).
 */
export function urlSegura(valor) {
  if (valor === null || valor === undefined) return null;
  // navegadores ignoram espaços e caracteres de controle no esquema ("java\tscript:")
  const limpo = String(valor).replace(/[\u0000-\u001F\u007F\s]+/g, "");
  if (!limpo) return null;
  // protocolo relativo leva para outro domínio; o navegador lê "\" como "/" ("/\evil.com" = "//evil.com")
  if (/^[/\\]{2}/.test(limpo)) return null;
  if (/^[/#?]/.test(limpo)) return limpo;
  const esquema = /^([a-z][a-z0-9+.-]*):/i.exec(limpo);
  if (esquema && /^https?$/i.test(esquema[1])) return limpo;
  return null;
}

/* ------------------------------------------------------------------ interface */

function el(tag, attrs = {}, filhos = []) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "href" || k === "src") {
      const seguro = urlSegura(v);
      if (seguro) e.setAttribute(k, seguro);
    } else if (k === "texto") e.textContent = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  for (const f of [].concat(filhos)) if (f) e.append(f);
  return e;
}

function resumo(perfil) {
  const partes = [];
  if (perfil.grupo) partes.push(GRUPOS[perfil.grupo]);
  if (perfil.trilha) partes.push(TRILHAS[perfil.trilha]);
  if (perfil.curso) partes.push(perfil.curso);
  if (perfil.semestre) partes.push(perfil.semestre + "º semestre");
  if (Array.isArray(perfil.disciplinas) && perfil.disciplinas.length) {
    partes.push(`${perfil.disciplinas.length} turma(s) do SIGAA`);
  }
  return partes.join(" · ");
}

/**
 * Faixa sempre visível com o perfil atual, botão de editar e de apagar.
 * (Risco da issue: perfil errado gera resposta errada com cara de certa.)
 */
export function montarPainel(alvo, { storage, aoMudar } = {}) {
  function desenhar(editando = false) {
    const perfil = carregar(storage);
    alvo.replaceChildren();
    alvo.classList.add("rumo-perfil");

    if (!editando) {
      const vazio = !resumo(perfil);
      alvo.append(
        el("span", { class: "rumo-perfil__rotulo", texto: "Seu perfil (só neste navegador): " }),
        el("strong", { "data-teste": "resumo", texto: vazio ? "nenhum — respostas genéricas" : resumo(perfil) }),
        el("button", { type: "button", texto: vazio ? "Preencher" : "Editar", onclick: () => desenhar(true) }),
        vazio ? null : el("button", {
          type: "button", "data-teste": "apagar", texto: "Apagar perfil",
          onclick: () => { apagar(storage); desenhar(); aoMudar && aoMudar({}); },
        }),
      );
      return;
    }

    const opcoes = (mapa, atual) => [el("option", { value: "", texto: "—" })].concat(
      Object.entries(mapa).map(([v, t]) => {
        const o = el("option", { value: v, texto: t });
        if (String(atual) === v) o.selected = true;
        return o;
      }));
    const grupo = el("select", { name: "grupo" }, opcoes(GRUPOS, perfil.grupo || ""));
    const trilha = el("select", { name: "trilha" }, opcoes(TRILHAS, perfil.trilha || ""));
    const curso = el("input", { name: "curso", maxlength: "60", placeholder: "ex.: Engenharia de Software" });
    curso.value = perfil.curso || "";
    const semestre = el("input", { name: "semestre", type: "number", min: "1", max: "12" });
    semestre.value = perfil.semestre || "";

    const form = el("form", {
      onsubmit: (ev) => {
        ev.preventDefault();
        const novo = salvar({ grupo: grupo.value, trilha: trilha.value, curso: curso.value, semestre: semestre.value }, storage);
        desenhar();
        aoMudar && aoMudar(novo);
      },
    }, [
      el("label", {}, ["Grupo de subsídio ", grupo]),
      el("label", {}, ["Trilha alimentar ", trilha]),
      el("label", {}, ["Curso ", curso]),
      el("label", {}, ["Semestre ", semestre]),
      el("button", { type: "submit", texto: "Salvar" }),
      el("button", { type: "button", texto: "Cancelar", onclick: () => desenhar() }),
    ]);
    alvo.append(form);
  }
  desenhar();
  globalThis.addEventListener && globalThis.addEventListener(EVENTO, () => desenhar());
  return { atualizar: () => desenhar() };
}

/**
 * "Quer que eu lembre seu grupo?" — oferecida no contexto, uma pergunta por vez.
 * Recusar grava a recusa (no próprio navegador) para não perguntar de novo.
 */
export function ofertaDeGrupo(alvo, { storage, aoEscolher } = {}) {
  const caixa = el("div", { class: "rumo-oferta", "data-teste": "oferta-grupo" }, [
    el("span", { texto: "Quer que eu lembre seu grupo? Assim, da próxima vez, respondo só o seu valor. " }),
  ]);
  for (const [g, nome] of Object.entries(GRUPOS)) {
    caixa.append(el("button", {
      type: "button", texto: nome,
      onclick: () => { const p = salvar({ grupo: g }, storage); caixa.remove(); aoEscolher && aoEscolher(p); },
    }));
  }
  caixa.append(el("button", {
    type: "button", texto: "Não, obrigado",
    onclick: () => { salvar({ recusou: ["grupo"] }, storage); caixa.remove(); },
  }));
  alvo.append(caixa);
  return caixa;
}

/* ------------------------------------------------------------------ Minha Semana (#59) */

const _DIAS_SIGAA = {
  2: "segunda-feira",
  3: "terça-feira",
  4: "quarta-feira",
  5: "quinta-feira",
  6: "sexta-feira",
  7: "sábado",
};

const _HORARIOS_SIGAA = {
  M: { 1: [480, 535], 2: [535, 590], 3: [600, 655], 4: [655, 710], 5: [720, 775] },
  T: { 1: [775, 830], 2: [840, 895], 3: [895, 950], 4: [960, 1015], 5: [1015, 1070], 6: [1080, 1135] },
  N: { 1: [1140, 1190], 2: [1190, 1240], 3: [1250, 1300], 4: [1300, 1350] },
};

function _fmtHhmm(min) {
  const aj = ((Math.trunc(min) % 1440) + 1440) % 1440;
  return `${String(Math.floor(aj / 60)).padStart(2, "0")}:${String(aj % 60).padStart(2, "0")}`;
}

function _fmtHoraBr(min) {
  const aj = ((Math.trunc(min) % 1440) + 1440) % 1440;
  const h = Math.floor(aj / 60);
  const m = aj % 60;
  return m ? `${h}h${String(m).padStart(2, "0")}` : `${h}h`;
}

function _fmtDuracao(min) {
  const t = Math.max(0, Math.trunc(min));
  if (t < 60) return `${t} min`;
  const h = Math.floor(t / 60);
  const r = t % 60;
  return r ? `${h}h${String(r).padStart(2, "0")}` : `${h}h`;
}

function parseFaixaMinutos(horario) {
  const m = /^\s*(\d{1,2})\s*(?::|h)\s*(\d{2})?\s*(?:[-–—]|a|as|às)\s*(\d{1,2})\s*(?::|h)\s*(\d{2})?\s*$/i.exec(String(horario || ""));
  if (!m) return null;
  const ini = Number(m[1]) * 60 + Number(m[2] || 0);
  const fim = Number(m[3]) * 60 + Number(m[4] || 0);
  if (ini < 0 || ini >= 1440 || fim <= ini || fim > 1440) return null;
  return [ini, fim];
}

/** Traduz códigos SIGAA (ex.: ``35T23``, ``24M5 24T1``) para dia e faixa de horário. */
export function decodificarHorarioSigaa(codigoHorario) {
  const texto = String(codigoHorario || "").toUpperCase();
  if (!texto.trim()) return [];
  const porDia = new Map();
  const re = /\b([2-7]+)([MTN])([1-6]+)\b/g;
  let match;
  while ((match = re.exec(texto)) !== null) {
    const [, diasCod, turno, slotsCod] = match;
    const mapaTurno = _HORARIOS_SIGAA[turno];
    if (!mapaTurno) continue;
    const slots = [...new Set([...slotsCod].map((c) => Number(c)).filter((n) => mapaTurno[n]))].sort((a, b) => a - b);
    if (!slots.length) continue;
    const blocos = [];
    for (const s of slots) {
      if (!blocos.length || s !== blocos[blocos.length - 1][blocos[blocos.length - 1].length - 1] + 1) blocos.push([s]);
      else blocos[blocos.length - 1].push(s);
    }
    for (const dCod of new Set([...diasCod])) {
      const diaNome = _DIAS_SIGAA[dCod];
      if (!diaNome) continue;
      if (!porDia.has(diaNome)) porDia.set(diaNome, []);
      for (const b of blocos) {
        porDia.get(diaNome).push([mapaTurno[b[0]][0], mapaTurno[b[b.length - 1]][1]]);
      }
    }
  }
  const saida = [];
  for (const diaNome of DIAS_SEMANA) {
    const intervalos = (porDia.get(diaNome) || []).sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    const mesclados = [];
    for (const [ini, fim] of intervalos) {
      if (!mesclados.length || ini > mesclados[mesclados.length - 1][1]) mesclados.push([ini, fim]);
      else if (fim > mesclados[mesclados.length - 1][1]) mesclados[mesclados.length - 1][1] = fim;
    }
    for (const [ini, fim] of mesclados) {
      saida.push({ dia: diaNome, horario: `${_fmtHhmm(ini)}-${_fmtHhmm(fim)}`, inicioMin: ini, fimMin: fim });
    }
  }
  return saida;
}

/**
 * Calcula horário conservador de saída apenas quando o motor de rotas informa ``tempoCaminhadaMin``.
 * Arredonda a caminhada para cima a favor do estudante e explicita a origem assumida (padrão: portaria).
 */
export function calcularHorarioSaida(inicioAulaMin, tempoCaminhadaMin, { margemMin = 4, origem = "portaria" } = {}) {
  if (!Number.isFinite(Number(inicioAulaMin))) return null;
  if (tempoCaminhadaMin === null || tempoCaminhadaMin === undefined || tempoCaminhadaMin === "" || typeof tempoCaminhadaMin === "boolean") {
    return null;
  }
  const bruto = Number(tempoCaminhadaMin);
  if (!Number.isFinite(bruto) || bruto < 0) return null;
  const caminhada = Math.ceil(bruto);
  const margem = Math.max(0, Math.trunc(Number.isFinite(Number(margemMin)) ? Number(margemMin) : 4));
  const origemLimpa = String(origem || "").trim() || "portaria";
  const antecedencia = caminhada + margem;
  const saidaMin = ((Math.trunc(Number(inicioAulaMin)) - antecedencia) % 1440 + 1440) % 1440;
  return {
    origem: origemLimpa,
    suposicaoOrigem: `Considerando saída a partir da ${origemLimpa} (origem padrão quando não informada).`,
    inicioAula: _fmtHhmm(inicioAulaMin),
    inicioAulaBr: _fmtHoraBr(inicioAulaMin),
    tempoCaminhadaMin: caminhada,
    margemMin: margem,
    antecedenciaTotalMin: antecedencia,
    horarioSaida: _fmtHhmm(saidaMin),
    horarioSaidaBr: _fmtHoraBr(saidaMin),
    arredondadoAFavor: true,
  };
}

function enriquecerSalaMapa(sala, resolverSala) {
  const salaLimpa = String(sala || "").trim();
  const base = {
    salaSigaa: salaLimpa,
    mapeada: false,
    predio: null,
    coordenada: null,
    urlMapa: null,
    hashMapa: null,
    status: !salaLimpa || /^n[aã]o informada$/i.test(salaLimpa) ? "nao_informada" : "pendente_contrato_grupo09",
  };
  if (!salaLimpa || typeof resolverSala !== "function") return base;
  let retorno = null;
  try {
    retorno = resolverSala(salaLimpa);
  } catch (_) {
    return { ...base, status: "erro_provedor_mapa" };
  }
  if (!retorno || typeof retorno !== "object") return { ...base, status: "nao_encontrada_grupo09" };
  const predio = String(retorno.predio || "").trim() || null;
  const coordenada = retorno.coordenada ?? null;
  const hashMapa = String(retorno.hashMapa || retorno.hash_mapa || "").trim() || null;
  let urlMapa = String(retorno.urlMapa || retorno.url_mapa || "").trim() || null;
  if (!urlMapa && hashMapa) {
    urlMapa = /^(\/|https?:|#)/.test(hashMapa) ? hashMapa : `/#${hashMapa}`;
  }
  urlMapa = urlSegura(urlMapa);
  const mapeada = Boolean(retorno.mapeada ?? (predio || coordenada || urlMapa || hashMapa));
  return {
    salaSigaa: salaLimpa,
    mapeada,
    predio,
    coordenada,
    urlMapa,
    hashMapa,
    status: mapeada ? "mapeada" : "nao_encontrada_grupo09",
  };
}

/** Gera aulas ordenadas, metadados de mapa plugáveis e alertas AI-first para um dia. */
export function analisarDia(diaNome, aulasDia = [], {
  calendario = null,
  resolverSala = null,
  calcularRota = null,
  origem = "portaria",
  margemMin = 4,
} = {}) {
  const aulasEnriquecidas = (Array.isArray(aulasDia) ? aulasDia : []).map((a) => {
    const faixa = Number.isFinite(a.inicioMin) && Number.isFinite(a.fimMin)
      ? [a.inicioMin, a.fimMin]
      : parseFaixaMinutos(a.horario);
    return {
      ...a,
      inicioMin: faixa ? faixa[0] : null,
      fimMin: faixa ? faixa[1] : null,
      mapa: enriquecerSalaMapa(a.sala, resolverSala),
    };
  }).sort((a, b) => (a.inicioMin ?? 9999) - (b.inicioMin ?? 9999)
    || String(a.horario || "").localeCompare(String(b.horario || ""))
    || String(a.codigo || "").localeCompare(String(b.codigo || "")));

  const insights = [];
  let bloqueadoPorCalendario = false;
  if (calendario && typeof calendario === "object") {
    const statusCal = calendario.status;
    const dBr = calendario.data_br || calendario.dataBr || "";
    const diaSem = calendario.dia_semana || calendario.diaSemana || diaNome;
    bloqueadoPorCalendario = Boolean(calendario.bloqueia_agenda ?? calendario.bloqueiaAgenda);
    if (statusCal === "feriado") {
      const fer = calendario.feriado?.nome || "feriado registrado";
      const cods = aulasEnriquecidas.map((a) => a.codigo || a.disciplina).filter(Boolean).join(", ");
      insights.push({
        tipo: "feriado_sem_aula",
        severidade: "alerta",
        fonte: "calendario",
        mensagem: aulasEnriquecidas.length
          ? `Em ${dBr} (${diaSem}) é feriado (${fer}): suas aulas regulares (${cods}) não ocorrem.`
          : `Em ${dBr} (${diaSem}) é feriado (${fer}): não há aulas nem expediente acadêmico na UnB.`,
      });
    } else if (statusCal === "fora_periodo_aulas" || statusCal === "domingo") {
      insights.push({
        tipo: "sem_aula_calendario",
        severidade: "alerta",
        fonte: "calendario",
        mensagem: calendario.resumo || `Não há aulas regulares em ${dBr} (${diaSem}).`,
      });
    } else if (statusCal === "ponto_facultativo") {
      const pf = calendario.ponto_facultativo?.nome || "ponto facultativo";
      insights.push({
        tipo: "ponto_facultativo",
        severidade: "atencao",
        fonte: "calendario",
        mensagem: `Em ${dBr} (${diaSem}) há ponto facultativo (${pf}); confirme com docente/unidade se haverá aula.`,
      });
    }
  }

  if (bloqueadoPorCalendario || !aulasEnriquecidas.length) {
    return {
      aulas: aulasEnriquecidas,
      insights,
      saidaRecomendada: null,
      intervalosApertados: [],
      janelasRu: [],
      bloqueadoPorCalendario,
    };
  }

  const comFaixa = aulasEnriquecidas.filter((a) => a.inicioMin !== null && a.fimMin !== null);
  let saidaRecomendada = null;
  if (comFaixa.length && typeof calcularRota === "function") {
    const primeira = comFaixa[0];
    let rota = null;
    try { rota = calcularRota(origem, primeira); } catch (_) { rota = null; }
    const tempoCam = typeof rota === "number"
      ? rota
      : (rota && typeof rota === "object" ? (rota.tempoCaminhadaMin ?? rota.tempo_caminhada_min ?? rota.minutos) : null);
    const origemEfetiva = (rota && typeof rota === "object" && rota.origem) ? rota.origem : origem;
    const calc = calcularHorarioSaida(primeira.inicioMin, tempoCam, { margemMin, origem: origemEfetiva });
    if (calc) {
      calc.codigo = primeira.codigo || "";
      calc.sala = primeira.sala || "não informada";
      calc.urlRota = urlSegura((rota && typeof rota === "object" && (rota.urlRota || rota.url_rota)) || primeira.mapa?.urlMapa || null);
      saidaRecomendada = calc;
      insights.push({
        tipo: "saida_antecipada",
        severidade: "info",
        fonte: "motor_rotas_grupo09",
        dados: calc,
        mensagem: `Na ${diaNome} você começa às ${calc.inicioAulaBr} em ${calc.sala}. Da ${calc.origem} são ${calc.tempoCaminhadaMin} min — saia ${calc.horarioSaidaBr} (margem ${calc.margemMin} min; ${calc.suposicaoOrigem.toLowerCase()}).`,
      });
    }
  }

  const intervalosApertados = [];
  for (let i = 0; i < comFaixa.length - 1; i++) {
    const ant = comFaixa[i];
    const prox = comFaixa[i + 1];
    const intervalo = prox.inicioMin - ant.fimMin;
    if (intervalo < 0 || intervalo > 15) continue;
    const predA = ant.mapa?.predio;
    const predB = prox.mapa?.predio;
    const salaA = ant.sala || "não informada";
    const salaB = prox.sala || "não informada";
    if (predA && predB && predA === predB) continue;
    if ((!predA || !predB) && sem_acento(salaA) === sem_acento(salaB)) continue;
    const prediosDistintos = (predA && predB) ? true : null;
    const msg = prediosDistintos
      ? `Suas aulas seguidas (${ant.codigo} em ${salaA} [${predA}] e ${prox.codigo} em ${salaB} [${predB}]) são em prédios diferentes, com ${intervalo} min de intervalo. É apertado.`
      : `Intervalo de ${intervalo} min entre ${ant.codigo} (${salaA}) e ${prox.codigo} (${salaB}); se ficarem em prédios diferentes (mapeamento Grupo 09 pendente), o deslocamento será apertado.`;
    const item = { tipo: "intervalo_apertado", severidade: "atencao", intervaloMin: intervalo, prediosDistintos, mensagem: msg };
    intervalosApertados.push(item);
    insights.push(item);
  }

  const janelasRu = [];
  const diaNorm = sem_acento(diaNome);
  if (diaNorm !== "sabado" && diaNorm !== "domingo") {
    for (let i = 0; i < comFaixa.length - 1; i++) {
      const fimAnt = comFaixa[i].fimMin;
      const iniProx = comFaixa[i + 1].inicioMin;
      const duracao = iniProx - fimAnt;
      if (duracao < 45) continue;
      for (const ru of HORARIOS_RU_GAMA) {
        const sobIni = Math.max(fimAnt, ru.inicioMin);
        const sobFim = Math.min(iniProx, ru.fimMin);
        if (sobFim - sobIni < 20) continue;
        const j = {
          tipo: "janela_ru",
          severidade: "info",
          fonte: "F03",
          janelaDuracaoMin: duracao,
          refeicao: ru.chave,
          ruHorarioOficial: ru.rotuloOficial,
          mensagem: `Você tem ${_fmtDuracao(duracao)} de janela (${_fmtHoraBr(fimAnt)} às ${_fmtHoraBr(iniProx)}) na ${diaNome} e o RU Gama abre para ${ru.rotulo.toLowerCase()} das ${ru.rotuloOficial}.`,
        };
        janelasRu.push(j);
        insights.push(j);
        break;
      }
    }
  }

  return {
    aulas: aulasEnriquecidas,
    insights,
    saidaRecomendada,
    intervalosApertados,
    janelasRu,
    bloqueadoPorCalendario: false,
  };
}

/** Agrupa as disciplinas salvas no navegador por dia (Seg–Sáb) com dia sem aula explícito. */
export function montarSemanaLocal(disciplinas = [], {
  calendarioPorDia = {},
  resolverSala = null,
  calcularRota = null,
  origem = "portaria",
  margemMin = 4,
} = {}) {
  const limpas = validar("disciplinas", disciplinas) || [];
  const porDia = Object.fromEntries(DIAS_SEMANA.map((d) => [d, []]));
  for (const disc of limpas) {
    for (const slot of decodificarHorarioSigaa(disc.horario)) {
      if (porDia[slot.dia]) {
        porDia[slot.dia].push({
          dia: slot.dia,
          horario: slot.horario,
          inicioMin: slot.inicioMin,
          fimMin: slot.fimMin,
          codigo: disc.codigo,
          turma: disc.turma,
          sala: disc.sala,
        });
      }
    }
  }
  const dias = DIAS_SEMANA.map((dia) => {
    const calDia = calendarioPorDia?.[dia] || null;
    const analise = analisarDia(dia, porDia[dia], { calendario: calDia, resolverSala, calcularRota, origem, margemMin });
    const diaSemAula = !analise.aulas.length || analise.bloqueadoPorCalendario;
    return {
      dia,
      temAula: Boolean(analise.aulas.length) && !analise.bloqueadoPorCalendario,
      diaSemAula,
      mensagemDiaSemAula: analise.bloqueadoPorCalendario && analise.insights[0]
        ? analise.insights[0].mensagem
        : (diaSemAula ? "Sem aulas cadastradas neste dia." : null),
      ...analise,
    };
  });
  return { temPerfil: Boolean(limpas.length), dias };
}

/** Componente interativo Minha Semana (#59) com dia sem aula explícito e ganchos plugáveis de mapa/rota. */
export function montarMinhaSemana(alvo, opcoesInicial = {}) {
  let opcoes = { ...opcoesInicial };
  const idxHoje = new Date().getDay();
  let diaSelecionado = opcoes.diaInicial && DIAS_SEMANA.includes(opcoes.diaInicial)
    ? opcoes.diaInicial
    : (idxHoje >= 1 && idxHoje <= 6 ? DIAS_SEMANA[idxHoje - 1] : DIAS_SEMANA[0]);

  function desenhar() {
    const perfil = carregar(opcoes.storage);
    const disciplinas = perfil.disciplinas || [];
    const semana = montarSemanaLocal(disciplinas, {
      calendarioPorDia: opcoes.calendarioPorDia || {},
      resolverSala: opcoes.resolverSala || null,
      calcularRota: opcoes.calcularRota || null,
      origem: opcoes.origem || "portaria",
      margemMin: opcoes.margemMin ?? 4,
    });
    const diaObj = semana.dias.find((d) => d.dia === diaSelecionado) || semana.dias[0];

    alvo.replaceChildren();
    alvo.classList.add("rumo-semana");

    const barra = el("div", { class: "rumo-semana__dias", role: "tablist" }, semana.dias.map((d) => {
      const ativo = d.dia === diaObj.dia;
      const contagem = d.temAula ? ` (${d.aulas.length})` : " (sem aula)";
      return el("button", {
        type: "button",
        "data-dia": d.dia,
        "aria-pressed": String(ativo),
        class: `rumo-semana__aba${ativo ? " ativa" : ""}${d.diaSemAula ? " sem-aula" : ""}`,
        texto: `${DIAS_ABREV[d.dia] || d.dia}${contagem}`,
        onclick: () => { diaSelecionado = d.dia; desenhar(); },
      });
    }));
    alvo.append(barra);

    const painelDia = el("div", { class: "rumo-semana__painel" });
    if (!disciplinas.length) {
      painelDia.append(el("p", {
        class: "rumo-semana__vazio",
        "data-teste": "dia-sem-aula",
        texto: "Sem aulas cadastradas neste dia — envie seu Comprovante de Matrícula acima para preencher sua semana.",
      }));
    } else if (diaObj.diaSemAula) {
      painelDia.append(el("p", {
        class: "rumo-semana__vazio",
        "data-teste": "dia-sem-aula",
        texto: diaObj.mensagemDiaSemAula || "Sem aulas cadastradas neste dia.",
      }));
    } else {
      const lista = el("ul", { class: "rumo-semana__aulas" });
      for (const a of diaObj.aulas) {
        const desc = `${a.horario} · ${a.codigo}${a.turma ? ` (Turma ${a.turma})` : ""} — Sala ${a.sala || "não informada"} `;
        const acaoMapa = a.mapa?.urlMapa
          ? el("a", { class: "rumo-semana__mapa", href: a.mapa.urlMapa, target: "_blank", rel: "noopener", texto: "Abrir no mapa" })
          : el("small", { class: "rumo-semana__mapa-pendente", texto: "(mapa pendente Grupo 09)" });
        lista.append(el("li", {}, [desc, acaoMapa]));
      }
      painelDia.append(lista);
    }

    if (diaObj.insights.length) {
      const boxInsights = el("ul", { class: "rumo-semana__insights" });
      for (const ins of diaObj.insights) {
        boxInsights.append(el("li", { class: `rumo-semana__insight ${ins.severidade || "info"}`, texto: ins.mensagem }));
      }
      painelDia.append(boxInsights);
    }
    alvo.append(painelDia);
  }

  desenhar();
  globalThis.addEventListener && globalThis.addEventListener(EVENTO, () => desenhar());
  return {
    atualizar(novasOpcoes = {}) { opcoes = { ...opcoes, ...novasOpcoes }; desenhar(); },
    selecionarDia(dia) { if (DIAS_SEMANA.includes(dia)) { diaSelecionado = dia; desenhar(); } },
  };
}

/* ------------------------------------------------------------------ extração client-side SIGAA (#60) */

const _ORDEM_TURNOS = { M: 0, T: 1, N: 2 };
const _FAIXA_PARA_SIGAA = (() => {
  const mapa = new Map();
  for (const [turno, slots] of Object.entries(_HORARIOS_SIGAA)) {
    for (const [slot, [ini, fim]] of Object.entries(slots)) {
      mapa.set(`${_fmtHhmm(ini)}-${_fmtHhmm(fim)}`, [turno, Number(slot)]);
    }
  }
  return mapa;
})();
const _SITUACOES_ATIVAS = new Set(["DEFERIDA", "MATRICULADO", "MATRICULADA"]);
const _CABECALHO_GRADE_RE = /\bseg\b.*\bter\b.*\bqua\b.*\bqui\b.*\bsex\b/;
const _LINHA_GRADE_RE = /^(\d{2}:\d{2})\s*-\s*(\d{2}:\d{2})\s+(.+)$/;
const _INICIO_TURMA_RE = /^[A-Z]{2,6}\d{3,4}[A-Z]?\s*-/;
const _LINHA_TURMA_SELECIONADA_RE = new RegExp(
  "^([A-Z]{2,6}\\d{3,4}[A-Z]?)\\s*-\\s*.*\\bTurma\\s+([A-Z0-9]{1,4})\\s+(.+?)\\s+"
  + "(DEFERIDA|INDEFERIDA|MATRICULAD[OA]|AGUARDANDO\\s+PROCESSAMENTO|"
  + "EXCLU[IÍ]DA|DESIST[EÊ]NCIA|CANCELADA|TRANCADA|PR[EÉ]-?MATRICULAD[OA])\\s*$",
  "i",
);

const _MENSAGEM_RECUSA_HISTORICO =
  "Histórico escolar não é aceito nesta etapa porque não informa horário nem sala das turmas "
  + "e concentra dados pessoais sensíveis (notas, menções e reprovações). Envie o Comprovante "
  + "ou Atestado de Matrícula do SIGAA, do qual mantemos apenas código da disciplina, turma, "
  + "horário e sala.";

const _MENSAGEM_SEM_DISCIPLINAS =
  "Não foi possível identificar disciplinas com código e horário do SIGAA no documento. "
  + "Verifique se o PDF é o Comprovante ou Atestado de Matrícula com texto selecionável "
  + "(PDFs escaneados como imagem ainda não são suportados).";

function _normalizarSmallCaps(texto) {
  return String(texto || "").replace(/\b([A-ZÀ-ÖØ-Ý]) ([A-ZÀ-ÖØ-Ý]{2,})\b/g, "$1$2");
}

function _normalizarAscii(texto) {
  return sem_acento(texto || "").replace(/\s+/g, " ").trim();
}

function _compactarHorariosSigaa(ocorrencias) {
  const porDiaTurno = new Map();
  for (const [diaDig, turno, slot] of ocorrencias) {
    const k = `${diaDig}|${turno}`;
    if (!porDiaTurno.has(k)) porDiaTurno.set(k, []);
    porDiaTurno.get(k).push(slot);
  }
  const porBloco = new Map();
  for (const [k, lista] of porDiaTurno.entries()) {
    const [diaDig, turno] = k.split("|");
    const ordenados = [...new Set(lista)].sort((a, b) => a - b);
    const runs = [];
    for (const s of ordenados) {
      if (!runs.length || s !== runs[runs.length - 1][runs[runs.length - 1].length - 1] + 1) runs.push([s]);
      else runs[runs.length - 1].push(s);
    }
    for (const run of runs) {
      const kb = `${turno}|${run.join(",")}`;
      if (!porBloco.has(kb)) porBloco.set(kb, { turno, run, dias: new Set() });
      porBloco.get(kb).dias.add(diaDig);
    }
  }
  const blocos = [...porBloco.values()].sort((a, b) =>
    (_ORDEM_TURNOS[a.turno] ?? 9) - (_ORDEM_TURNOS[b.turno] ?? 9)
    || a.run[0] - b.run[0]
    || [...a.dias].sort().join("").localeCompare([...b.dias].sort().join("")));
  return blocos.map((b) => `${[...b.dias].sort().join("")}${b.turno}${b.run.join("")}`).join(" ");
}

function _extrairGradeHorariosSigaa(texto) {
  const ocorrencias = new Map();
  let emGrade = false;
  for (const raw of String(texto || "").split(/\r?\n/)) {
    const limpa = raw.replace(/\s+/g, " ").trim();
    if (!limpa) continue;
    const norm = _normalizarAscii(_normalizarSmallCaps(limpa));
    if (!emGrade) {
      if (_CABECALHO_GRADE_RE.test(norm)) emGrade = true;
      continue;
    }
    const m = _LINHA_GRADE_RE.exec(limpa);
    if (!m) {
      if (norm.startsWith("para verificar") || norm.startsWith("numero do documento") || norm.startsWith("codigo de verificacao")) {
        break;
      }
      continue;
    }
    const [, ini, fim, resto] = m;
    const chaveSlot = _FAIXA_PARA_SIGAA.get(`${ini}-${fim}`);
    if (!chaveSlot) continue;
    const [turno, slot] = chaveSlot;
    resto.split(/\s+/).slice(0, 6).forEach((celula, idxCol) => {
      const token = celula.trim().toUpperCase();
      if (token === "---" || !/^[A-Z]{2,6}\d{3,4}[A-Z]?$/.test(token)) return;
      if (!ocorrencias.has(token)) ocorrencias.set(token, []);
      const assinatura = `${idxCol + 2}|${turno}|${slot}`;
      const arr = ocorrencias.get(token);
      if (!arr.some((item) => item[3] === assinatura)) {
        arr.push([String(idxCol + 2), turno, slot, assinatura]);
      }
    });
  }
  const out = {};
  for (const [cod, ocs] of ocorrencias.entries()) out[cod] = _compactarHorariosSigaa(ocs);
  return out;
}

function _extrairTurmasSelecionadas(texto) {
  const linhasSecao = [];
  let naSecao = false;
  let cabecalhoVisto = false;
  for (const raw of String(texto || "").split(/\r?\n/)) {
    const limpa = raw.replace(/\s+/g, " ").trim();
    if (!limpa) continue;
    const normSc = _normalizarAscii(_normalizarSmallCaps(limpa));
    if (!naSecao) {
      if (normSc.includes("turmas selecionadas")) naSecao = true;
      else if (normSc.includes("componente curricular") && normSc.includes("situacao")) {
        naSecao = true;
        cabecalhoVisto = true;
      }
      continue;
    }
    if (_CABECALHO_GRADE_RE.test(normSc) || _LINHA_GRADE_RE.test(limpa)) break;
    if (normSc.startsWith("para verificar") || normSc.startsWith("numero do documento") || normSc.startsWith("codigo de verificacao")) {
      break;
    }
    if (!cabecalhoVisto && normSc.includes("componente curricular") && normSc.includes("turma")) {
      cabecalhoVisto = true;
      continue;
    }
    linhasSecao.push(limpa);
  }
  if (!naSecao) return [false, []];
  const entradas = [];
  for (const linha of linhasSecao) {
    if (_INICIO_TURMA_RE.test(linha.toUpperCase())) entradas.push(linha);
    else if (entradas.length) entradas[entradas.length - 1] = `${entradas[entradas.length - 1]} ${linha}`.trim();
  }
  const ativas = [];
  for (const entrada of entradas) {
    const m = _LINHA_TURMA_SELECIONADA_RE.exec(entrada);
    if (!m) continue;
    const [, codigo, turma, sala, situacao] = m;
    if (!_SITUACOES_ATIVAS.has(_normalizarAscii(situacao).toUpperCase())) continue;
    ativas.push({ codigo: codigo.toUpperCase(), turma: turma.toUpperCase(), sala: sala.trim() });
  }
  return [true, ativas];
}

function _extrairCamposSegmento(segmento) {
  const upper = segmento.toUpperCase();
  const re = /\b([2-7]+)([MTN])([1-6]+)\b/g;
  const horarios = [];
  let primeiroMatch = null;
  let ultimoMatch = null;
  let m;
  while ((m = re.exec(upper)) !== null) {
    if (!primeiroMatch) primeiroMatch = m;
    ultimoMatch = m;
    horarios.push(m[0]);
  }
  if (!horarios.length) return ["", "", ""];
  const antes = primeiroMatch ? segmento.slice(0, primeiroMatch.index) : "";
  const depois = ultimoMatch ? segmento.slice(ultimoMatch.index + ultimoMatch[0].length) : "";
  let turma = "";
  const mTurma = /\bTurma[:\s]+([A-Z0-9]{1,4})\b/i.exec(segmento);
  if (mTurma) turma = mTurma[1].toUpperCase();
  else {
    const mTurmaPos = /\b(\d{2}|T\d{1,2}|[A-Z])\s*$/.exec(antes.trim());
    if (mTurmaPos) turma = mTurmaPos[1].toUpperCase();
  }
  let salaBruta = "";
  const mSala = /\b(?:Sala|Local|Audit[oó]rio)[:\s]+([A-Za-zÀ-ÿ0-9._/\- ]{1,40})/i.exec(depois);
  if (mSala) salaBruta = mSala[1];
  else {
    const trecho = depois.replace(/^[\s\-–|·:\t]+|[\s\-–|·:\t]+$/g, "");
    salaBruta = trecho.split(/\b(?:Matriculad[oa]|Confirmad[oa]|Ativo|Deferid[oa]|Situa[cç][aã]o)\b/i)[0];
  }
  const salaLimpa = salaBruta.replace(/\s+/g, " ").trim().slice(0, 60);
  return [turma, horarios.join(" "), contemPiiProibido(salaLimpa) ? "" : salaLimpa];
}

/** Classifica texto de PDF acadêmico em comprovante_matricula, historico_escolar ou desconhecido (#60). */
export function detectarTipoDocumento(texto) {
  const bruto = String(texto || "");
  const norm = _normalizarAscii(_normalizarSmallCaps(bruto));
  if (!norm) return "desconhecido";
  const temHorarioSigaa = /\b([2-7]+)([MTN])([1-6]+)\b/.test(bruto.toUpperCase());
  const linhas = bruto.split(/\r?\n/).map((l) => l.replace(/\s+/g, " ").trim());
  const temGradeSigaa = _CABECALHO_GRADE_RE.test(norm) && linhas.some((l) => _LINHA_GRADE_RE.test(l));
  const indicaComprovante = norm.includes("comprovante de solicitacao de matricula")
    || norm.includes("atestado de matricula")
    || norm.includes("comprovante de matricula")
    || norm.includes("turmas matriculadas")
    || norm.includes("turmas selecionadas");
  const mencionaHistorico = /\b(?:SS|MS|MM|MI|II|SR)\b/.test(bruto);
  const indicaHistorico = norm.includes("historico escolar")
    || norm.includes("indice de rendimento academico")
    || (norm.includes("componente curricular") && mencionaHistorico && !temHorarioSigaa && !temGradeSigaa);
  if (indicaHistorico && !temHorarioSigaa && !temGradeSigaa) return "historico_escolar";
  if (indicaComprovante || temGradeSigaa || (temHorarioSigaa && /\b([A-Z]{2,4}\d{3,4}[A-Z]?)\b/.test(bruto.toUpperCase()))) {
    return "comprovante_matricula";
  }
  if (indicaHistorico) return "historico_escolar";
  return "desconhecido";
}

/** Extrai e sanitiza apenas (codigo, turma, horario, sala) do texto de comprovante SIGAA no navegador (#60). */
export function extrairDisciplinasDeTexto(texto) {
  if (!texto) return [];
  const bruto = String(texto);
  const grade = _extrairGradeHorariosSigaa(bruto);
  const [temSecaoTurmas, turmasAtivas] = _extrairTurmasSelecionadas(bruto);
  if (temSecaoTurmas || Object.keys(grade).length) {
    const registros = [];
    const vistos = new Set();
    const codigosTurmas = new Set();
    for (const item of turmasAtivas) {
      codigosTurmas.add(item.codigo);
      const reg = validarDisciplina({ codigo: item.codigo, turma: item.turma, horario: grade[item.codigo] || "", sala: item.sala });
      if (!reg) continue;
      const chave = `${reg.codigo}|${reg.turma}|${reg.horario}|${reg.sala}`;
      if (!vistos.has(chave)) { vistos.add(chave); registros.push(reg); }
    }
    for (const [cod, horarioCod] of Object.entries(grade)) {
      if (codigosTurmas.has(cod)) continue;
      const reg = validarDisciplina({ codigo: cod, turma: "", horario: horarioCod, sala: "" });
      if (!reg) continue;
      const chave = `${reg.codigo}|${reg.turma}|${reg.horario}|${reg.sala}`;
      if (!vistos.has(chave)) { vistos.add(chave); registros.push(reg); }
    }
    return registros;
  }

  const linhas = bruto.split(/\r?\n/).map((l) => l.replace(/\s+/g, " ").trim()).filter(Boolean);
  const registros = [];
  const vistos = new Set();
  const codRe = /\b([A-Z]{2,4}\d{3,4}[A-Z]?)\b/;
  for (let idx = 0; idx < linhas.length; idx++) {
    const linha = linhas[idx];
    const m = codRe.exec(linha.toUpperCase());
    if (!m) continue;
    let segmento = linha.slice(m.index + m[0].length);
    if (!/\b([2-7]+)([MTN])([1-6]+)\b/.test(segmento.toUpperCase()) && idx + 1 < linhas.length) {
      const prox = linhas[idx + 1];
      if (!codRe.test(prox.toUpperCase())) segmento = `${segmento} ${prox}`.trim();
    }
    const [turma, horarioSigaa, sala] = _extrairCamposSegmento(segmento);
    if (!horarioSigaa) continue;
    const reg = validarDisciplina({ codigo: m[1], turma, horario: horarioSigaa, sala });
    if (!reg) continue;
    const chave = `${reg.codigo}|${reg.turma}|${reg.horario}|${reg.sala}`;
    if (!vistos.has(chave)) { vistos.add(chave); registros.push(reg); }
  }
  return registros;
}

/**
 * Executa o fluxo completo no navegador a partir de texto já lido do PDF (ex.: via pdf.js):
 * classifica o documento, recusa histórico escolar, extrai apenas os 4 campos e descarta PII (#60).
 */
export function processarTextoComprovante(texto) {
  const tipo = detectarTipoDocumento(texto);
  const disciplinas = extrairDisciplinasDeTexto(texto);
  if (tipo === "historico_escolar" && !disciplinas.length) {
    return {
      sucesso: false,
      recusado: true,
      tipo_documento: tipo,
      motivo: "historico_escolar_nao_suportado",
      mensagem: _MENSAGEM_RECUSA_HISTORICO,
      disciplinas: [],
      campos_mantidos: [...CAMPOS_DISCIPLINA],
      persistido_em_servidor: false,
      enviado_llm_externo: false,
      processado_no_navegador: true,
    };
  }
  if (!disciplinas.length) {
    return {
      sucesso: false,
      recusado: true,
      tipo_documento: tipo,
      motivo: "sem_disciplinas_validas",
      mensagem: _MENSAGEM_SEM_DISCIPLINAS,
      disciplinas: [],
      campos_mantidos: [...CAMPOS_DISCIPLINA],
      persistido_em_servidor: false,
      enviado_llm_externo: false,
      processado_no_navegador: true,
    };
  }
  return {
    sucesso: true,
    recusado: false,
    tipo_documento: tipo,
    disciplinas,
    campos_mantidos: [...CAMPOS_DISCIPLINA],
    persistido_em_servidor: false,
    enviado_llm_externo: false,
    processado_no_navegador: true,
  };
}
