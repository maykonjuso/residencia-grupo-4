// Critérios de aceite da issue #125 (personas fictícias).
// Rodar:  cd rag/web && npm test     (ou: node --test rag/web/)
import { test } from "node:test";
import assert from "node:assert/strict";
import * as perfil from "./rumo-perfil.js";
import * as personas from "./rumo-personas.js";

function memoria() {
  const m = new Map();
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k),
  };
}

test("existem exatamente três personas, com ids únicos", () => {
  assert.equal(personas.PERSONAS.length, 3);
  assert.equal(new Set(personas.PERSONAS.map((p) => p.id)).size, 3);
});

test("nenhuma persona carrega dado pessoal real (RNF06)", () => {
  for (const p of personas.PERSONAS) {
    const tudo = JSON.stringify(p);
    assert.equal(perfil.contemPiiProibido(tudo), false, p.id);
    assert.ok(!("nome" in p.perfil) && !("matricula" in p.perfil), p.id);
  }
});

test("todo campo de toda persona sobrevive à validação do perfil", () => {
  for (const p of personas.PERSONAS) {
    const salvo = personas.aplicar(p.id, memoria());
    for (const campo of Object.keys(p.perfil)) {
      assert.notEqual(salvo[campo], undefined, `${p.id}.${campo} foi descartado`);
    }
    if (p.perfil.disciplinas) assert.equal(salvo.disciplinas.length, p.perfil.disciplinas.length);
  }
});

test("persona A: Grupo II responde R$ 4,50 e a grade tem intervalo apertado", () => {
  const s = memoria();
  personas.aplicar("completo", s);
  const p = perfil.carregar(s);
  const fonte = { doc_id: "F04", pagina: 1 };
  const tabela = { grupos: { II: { almoco: { valor: 4.5, fonte } } } };
  assert.match(perfil.respostaDePreco(p, tabela, "quanto custa o almoço?").texto, /R\$ 4,50 — valor do Grupo II/);
  const semana = perfil.montarSemanaLocal(p.disciplinas);
  const segunda = semana.dias.find((d) => d.dia === "segunda-feira");
  assert.ok(segunda.intervalosApertados.length >= 1);
});

test("persona B: isenta e com dia sem aula na semana", () => {
  const s = memoria();
  personas.aplicar("so-comprovante", s);
  const p = perfil.carregar(s);
  assert.equal(p.grupo, "I");
  const semana = perfil.montarSemanaLocal(p.disciplinas);
  const sexta = semana.dias.find((d) => d.dia === "sexta-feira");
  assert.equal(sexta.diaSemAula, true);
});

test("persona C: sem disciplinas, semana vazia", () => {
  const s = memoria();
  personas.aplicar("sem-documentos", s);
  const p = perfil.carregar(s);
  assert.equal(p.disciplinas, undefined);
  assert.equal(perfil.montarSemanaLocal(p.disciplinas || []).temPerfil, false);
});

test("trocar de persona substitui o perfil, sem sobrar campo da anterior", () => {
  const s = memoria();
  personas.aplicar("completo", s);
  personas.aplicar("sem-documentos", s);
  const p = perfil.carregar(s);
  assert.equal(p.semestre, undefined);
  assert.equal(p.disciplinas, undefined);
  assert.equal(personas.ativa(s), "sem-documentos");
});

test("limpar volta ao modo anônimo", () => {
  const s = memoria();
  personas.aplicar("completo", s);
  personas.limpar(s);
  assert.deepEqual(perfil.carregar(s), {});
  assert.equal(personas.ativa(s), null);
});

test("editar o perfil à mão deixa de contar como persona", () => {
  const s = memoria();
  personas.aplicar("so-comprovante", s);
  assert.equal(personas.ativa(s), "so-comprovante");
  perfil.salvar({ grupo: "III" }, s);
  assert.equal(personas.ativa(s), null);
});

test("persona desconhecida é erro, não perfil vazio silencioso", () => {
  assert.throws(() => personas.aplicar("nao-existe", memoria()), /Persona desconhecida/);
});
