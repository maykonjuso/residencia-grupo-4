// OWASP LLM05 (Improper Output Handling) no front-end do RUmo — issue #143.
// Rodar:  cd rag/web && npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as perfil from "./rumo-perfil.js";

const PAYLOAD_XSS = '<img src=x onerror=alert(1)>';

test("urlSegura aceita http(s) e caminhos do próprio site", () => {
  for (const ok of [
    "https://www.ru.unb.br/cardapio.pdf",
    "http://fcte.unb.br",
    "HTTPS://Exemplo.com/a?b=1",
    "/#ued/S1",
    "#uac/I10",
    "?data=2026-12-07",
  ]) {
    assert.equal(perfil.urlSegura(ok), ok, ok);
  }
});

test("urlSegura recusa javascript:, data:, vbscript: e disfarces", () => {
  for (const ruim of [
    "javascript:alert(1)",
    "JavaScript:alert(1)",
    " javascript:alert(1)",
    "java\tscript:alert(1)",
    "java\nscript:alert(1)",
    "\u0001javascript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "vbscript:msgbox(1)",
    "file:///etc/passwd",
    "//evil.example/x",
    "/\\evil.example/x",
    "/\\/evil.example/x",
    "\\\\evil.example/x",
    "/\t/evil.example/x",
    "",
    null,
    undefined,
  ]) {
    assert.equal(perfil.urlSegura(ruim), null, JSON.stringify(ruim));
  }
});

test("link de mapa vindo do provedor do Grupo 09 não aceita javascript:", () => {
  const dia = perfil.analisarDia(
    "segunda-feira",
    [{ codigo: "FGA0208", horario: "2M12", sala: "S4" }],
    {
      resolverSala: () => ({ predio: "UED", urlMapa: "javascript:alert(document.cookie)" }),
      calcularRota: () => ({ tempoCaminhadaMin: 5, urlRota: "data:text/html,<script>alert(1)</script>" }),
    },
  );
  assert.equal(dia.aulas[0].mapa.urlMapa, null);
  if (dia.saidaRecomendada) assert.equal(dia.saidaRecomendada.urlRota, null);
});

test("link de mapa legítimo continua funcionando", () => {
  const dia = perfil.analisarDia(
    "segunda-feira",
    [{ codigo: "FGA0208", horario: "2M12", sala: "S4" }],
    { resolverSala: () => ({ predio: "UED", hashMapa: "ued/S4" }) },
  );
  assert.equal(dia.aulas[0].mapa.urlMapa, "/#ued/S4");
});

test("o chat da demo põe a resposta do LLM como texto, nunca como HTML", () => {
  const html = readFileSync(new URL("./demo-perfil.html", import.meta.url), "utf8");
  const msg = html.slice(html.indexOf("function msg("), html.indexOf("async function perguntar("));
  assert.match(msg, /textContent\s*=\s*texto/);
  assert.doesNotMatch(msg, /innerHTML/);
  // nenhum innerHTML recebe dado vindo da API em todo o arquivo
  for (const linha of html.split("\n").filter((l) => l.includes("innerHTML"))) {
    assert.doesNotMatch(linha, /resposta|fontes|\.url|\$\{/, linha.trim());
  }
});

test("o módulo de perfil não usa innerHTML nem insertAdjacentHTML", () => {
  const js = readFileSync(new URL("./rumo-perfil.js", import.meta.url), "utf8");
  assert.doesNotMatch(js, /\.innerHTML\s*=|insertAdjacentHTML|outerHTML\s*=/);
});

test("páginas da GitPage passam os links de fontes por urlSegura", () => {
  for (const arq of ["esteira.js", "rumo.js"]) {
    const js = readFileSync(new URL(`../../docs/javascripts/${arq}`, import.meta.url), "utf8");
    assert.match(js, /function urlSegura\(/, arq);
    assert.doesNotMatch(js, /\.href\s*=\s*f\.url|href="'\s*\+\s*esc\(f\.url\)/, arq);
  }
});

test("urlSegura da GitPage barra o mesmo que a do perfil", () => {
  const casos = ["https://ok.example/a", "/pagina", "#ancora", "javascript:alert(1)",
    "java\tscript:alert(1)", "data:text/html,x", "//evil.example", "/\\evil.example",
    "\\\\evil.example", "/\t/evil.example", ""];
  for (const arq of ["esteira.js", "rumo.js"]) {
    const js = readFileSync(new URL(`../../docs/javascripts/${arq}`, import.meta.url), "utf8");
    const fonte = /function urlSegura\(v\) \{[\s\S]*?\n  \}/.exec(js);
    assert.ok(fonte, arq);
    const urlSeguraPagina = new Function(`${fonte[0]}; return urlSegura;`)();
    for (const c of casos) {
      assert.equal(urlSeguraPagina(c), perfil.urlSegura(c), `${arq}: ${JSON.stringify(c)}`);
    }
  }
});

test("as respostas da GitPage escapam HTML antes de realçar as citações", () => {
  for (const [arq, fn] of [["esteira.js", "realcar"], ["rumo.js", "realcarCitacoes"]]) {
    const js = readFileSync(new URL(`../../docs/javascripts/${arq}`, import.meta.url), "utf8");
    assert.match(js, new RegExp(`function ${fn}\\(t\\)\\s*\\{\\s*return esc\\(t\\)`), arq);
  }
  assert.ok(PAYLOAD_XSS.includes("onerror")); // payload usado no roteiro manual do PR
});
