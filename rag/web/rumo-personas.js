/* Personas fictícias pré-configuradas do RUmo (issue #125 · RF01, RF02 · RNF06 · RN-05).

   Três perfis de estudante 100% sintéticos para demonstração, testes exploratórios e
   apresentação à banca, sem login e sem upload de PDF. Aplicar uma persona é só gravar,
   pelo próprio rumo-perfil.js, os mesmos campos que a pessoa preencheria à mão — tudo fica
   no localStorage do navegador, na chave de sempre (rumo.perfil.v1), e nada vai ao servidor.

   As turmas são da oferta pública de 2026.2 da FCTE (rag/dados/curados/oferta_turmas_fcte_2026-2.md,
   consulta pública do SIGAA); a combinação delas em uma "pessoa" é inventada. Nenhuma persona
   tem nome, matrícula, CPF, e-mail ou nota.

   Uso:

     import * as personas from "./rumo-personas.js";
     personas.montarSeletor(document.querySelector("#personas"));
*/

import * as perfil from "./rumo-perfil.js";

export const PERSONAS = [
  {
    id: "completo",
    rotulo: "Persona A · perfil completo",
    descricao:
      "Engenharia de Software, 6º semestre, Grupo II (almoço R$ 4,50), vegetariana estrita. "
      + "Grade cheia: intervalo apertado na segunda e janela de almoço na terça.",
    perfil: {
      curso: "Engenharia de Software",
      semestre: 6,
      grupo: "II",
      trilha: "vegano",
      disciplinas: [
        { codigo: "FGA0208", turma: "01", horario: "26M12", sala: "S4" },
        { codigo: "FGA0124", turma: "01", horario: "26M34", sala: "S3" },
        { codigo: "FGA0314", turma: "01", horario: "35M12", sala: "I10" },
        { codigo: "FGA0060", turma: "02", horario: "35T23", sala: "I10" },
        { codigo: "FGA0315", turma: "02", horario: "24T23", sala: "S6" },
      ],
    },
    // Ainda sem campo no perfil: entram quando o Fluxograma e o filtro de alergênicos
    // tiverem onde guardar isso (ver "Pendências" no PR da #125).
    pendente: { evitar: ["leite", "soja"], historico: "aprovadas até o 5º semestre" },
  },
  {
    id: "so-comprovante",
    rotulo: "Persona B · só comprovante",
    descricao:
      "Engenharia de Energia, 4º semestre, Grupo I (isento), cardápio padrão. "
      + "Sem histórico; quinta e sexta sem aula.",
    perfil: {
      curso: "Engenharia de Energia",
      semestre: 4,
      grupo: "I",
      trilha: "padrao",
      disciplinas: [
        { codigo: "FGA0104", turma: "01", horario: "24M34", sala: "I1" },
        { codigo: "FGA0119", turma: "01", horario: "24T23", sala: "I3" },
        { codigo: "FGA0120", turma: "02", horario: "3T45", sala: "Termofluidos" },
      ],
    },
    pendente: {},
  },
  {
    id: "sem-documentos",
    rotulo: "Persona C · sem documentos",
    descricao:
      "Engenharia Aeroespacial, Grupo IV (almoço R$ 2,50), ovolactovegetariana. "
      + "Sem comprovante nem histórico: semana vazia e Fluxograma em modo exploração.",
    perfil: {
      curso: "Engenharia Aeroespacial",
      grupo: "IV",
      trilha: "ovolacto",
    },
    pendente: { evitar: ["gluten"] },
  },
];

export function buscar(id) {
  return PERSONAS.find((p) => p.id === id) || null;
}

/** Troca o perfil inteiro pelo da persona (sem misturar com o que estava salvo). */
export function aplicar(id, storage) {
  const persona = buscar(id);
  if (!persona) throw new Error(`Persona desconhecida: ${id}`);
  perfil.apagar(storage);
  return perfil.salvar(persona.perfil, storage);
}

/** "Limpar perfil / modo anônimo": volta ao comportamento genérico. */
export function limpar(storage) {
  perfil.apagar(storage);
}

const assinatura = (p) => JSON.stringify(
  perfil.CAMPOS.map((c) => [c, p[c] === undefined ? null : p[c]]),
);

/** Qual persona está ativa agora? null se o perfil foi editado à mão ou está vazio. */
export function ativa(storage) {
  const atual = assinatura(perfil.carregar(storage));
  for (const persona of PERSONAS) {
    const esperado = {};
    for (const campo of perfil.CAMPOS) {
      const v = perfil.validar(campo, persona.perfil[campo]);
      if (v !== null) esperado[campo] = v;
    }
    if (assinatura(esperado) === atual) return persona.id;
  }
  return null;
}

/* ------------------------------------------------------------------ interface */

/**
 * Seletor discreto: um <select> com as três personas e o modo anônimo.
 * Trocar de persona dispara o evento rumo:perfil, e quem já escuta (Home, Cardápio,
 * Minha Semana) se redesenha sozinho.
 */
export function montarSeletor(alvo, { storage, aoMudar } = {}) {
  alvo.replaceChildren();
  alvo.classList.add("rumo-personas");

  const select = document.createElement("select");
  select.setAttribute("aria-label", "Persona de demonstração");
  const anon = new Option("Modo anônimo (sem perfil)", "");
  select.append(anon);
  for (const p of PERSONAS) select.append(new Option(p.rotulo, p.id));

  const descricao = document.createElement("small");
  descricao.className = "rumo-personas__descricao";

  const limparBtn = document.createElement("button");
  limparBtn.type = "button";
  limparBtn.textContent = "Limpar perfil / modo anônimo";

  function sincronizar() {
    const id = ativa(storage);
    select.value = id || "";
    const persona = buscar(id);
    descricao.textContent = persona
      ? persona.descricao + " Dados fictícios, só neste navegador."
      : "Escolha uma persona fictícia para demonstrar o RUmo sem login e sem enviar documentos.";
  }

  select.addEventListener("change", () => {
    const novo = select.value ? aplicar(select.value, storage) : (limpar(storage), {});
    sincronizar();
    aoMudar && aoMudar(novo);
  });
  limparBtn.addEventListener("click", () => {
    limpar(storage);
    sincronizar();
    aoMudar && aoMudar({});
  });

  const rotulo = document.createElement("label");
  rotulo.append("Demonstração: ", select);
  alvo.append(rotulo, limparBtn, descricao);
  sincronizar();
  globalThis.addEventListener && globalThis.addEventListener(perfil.EVENTO, sincronizar);
  return { atualizar: sincronizar };
}
