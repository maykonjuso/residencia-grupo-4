"""CORS restrito e /docs desligado (OWASP API8:2023 · issue #143).

`api.py` lê RUMO_CORS_ORIGINS e RUMO_DOCS_ATIVO na importação, por isso cada cenário roda
num processo Python separado, com as variáveis de ambiente que a VM da Azure vai usar.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

RAG = Path(__file__).resolve().parents[1]
FRONT = "https://fcte-mapping.exemplo.app"
INTRUSO = "https://site-malicioso.exemplo"

_SONDA = r"""
import json, sys
from fastapi.testclient import TestClient
from rumo_rag import api

c = TestClient(api.app)
out = {}
for origem in sys.argv[1:]:
    r = c.options("/perguntar", headers={
        "Origin": origem,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type",
    })
    out[origem] = {"status": r.status_code, "acao": r.headers.get("access-control-allow-origin")}
    g = c.get("/saude", headers={"Origin": origem})
    out[origem]["saude"] = g.status_code
    out[origem]["acao_get"] = g.headers.get("access-control-allow-origin")
for rota in ("/docs", "/redoc", "/openapi.json"):
    out[rota] = c.get(rota).status_code
print("RESULTADO" + json.dumps(out))
"""


def _sondar(env_extra: dict, *origens: str, remover: tuple = ()) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in remover}
    env = {**env, "RUMO_BUSCA": "bm25", "RUMO_LLM_BACKEND": "extrativo",
           "RUMO_USAR_D1": "0", "RUMO_CARDAPIO_AUTO_FETCH": "0", **env_extra}
    proc = subprocess.run(
        [sys.executable, "-c", _SONDA, *origens],
        cwd=RAG, env=env, capture_output=True, text=True, timeout=180,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    linha = next(l for l in proc.stdout.splitlines() if l.startswith("RESULTADO"))
    return json.loads(linha[len("RESULTADO"):])


def test_cors_restrito_libera_so_o_front_e_bloqueia_intruso():
    r = _sondar({"RUMO_CORS_ORIGINS": FRONT, "RUMO_DOCS_ATIVO": "1"}, FRONT, INTRUSO)

    assert r[FRONT]["status"] == 200
    assert r[FRONT]["acao"] == FRONT
    assert r[FRONT]["acao_get"] == FRONT

    # o navegador do intruso não recebe Access-Control-Allow-Origin e barra a leitura
    assert r[INTRUSO]["status"] == 400
    assert r[INTRUSO]["acao"] is None
    assert r[INTRUSO]["acao_get"] is None

    # a aplicação continua funcionando normalmente
    assert r[FRONT]["saude"] == 200


def test_sem_variavel_o_padrao_continua_wildcard_para_desenvolvimento():
    r = _sondar({"RUMO_DOCS_ATIVO": "1"}, INTRUSO, remover=("RUMO_CORS_ORIGINS",))
    assert r[INTRUSO]["acao"] in ("*", INTRUSO)


def test_docs_desligado_em_producao():
    r = _sondar({"RUMO_CORS_ORIGINS": FRONT, "RUMO_DOCS_ATIVO": "0"}, FRONT)
    assert r["/docs"] == 404
    assert r["/redoc"] == 404
    assert r["/openapi.json"] == 404


def test_docs_ligado_por_padrao_no_desenvolvimento():
    r = _sondar({"RUMO_CORS_ORIGINS": FRONT, "RUMO_DOCS_ATIVO": "1"}, FRONT)
    assert r["/docs"] == 200
    assert r["/openapi.json"] == 200
