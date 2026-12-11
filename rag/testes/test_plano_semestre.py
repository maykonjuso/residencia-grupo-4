"""O que te trava e plano do próximo semestre (rumo_rag/plano_semestre.py): determinísticos, sem LLM."""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rumo_rag import api  # noqa: E402
from rumo_rag.grafo_curricular import carregar_repositorio_grafos  # noqa: E402
from rumo_rag.plano_semestre import _choca, o_que_te_trava, plano_semestre  # noqa: E402
from rumo_rag.turmas import carregar_oferta_turmas  # noqa: E402


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api, "TOKEN", "")
    return TestClient(api.app)

PRIMEIRO = {"CIC0004", "FGA0163", "FGA0168", "FGA0302", "MAT0025"}


def _grafo():
    return carregar_repositorio_grafos().por_id("software-2024-2")


def test_o_que_te_trava_ordena_por_impacto_em_cadeia():
    travas = o_que_te_trava(_grafo(), PRIMEIRO, set())
    assert travas[0]["codigo"] == "FGA0158"          # Orientação a Objetos segura 4 adiante
    assert [t["impacto"] for t in travas] == sorted((t["impacto"] for t in travas), reverse=True)
    mds = next(t for t in travas if t["codigo"] == "FGA0312")
    assert mds["falta_antes"] == ["FGA0158"] and mds["liberada"] is False


def test_plano_nao_choca_horario_e_respeita_creditos():
    grafo, oferta = _grafo(), carregar_oferta_turmas()
    plano = plano_semestre(grafo, PRIMEIRO, set(), oferta, max_creditos=12)
    assert plano["creditos"] <= 12 and plano["escolhidas"][0]["codigo"] == "FGA0158"
    horarios = [oferta.por_codigo(e["codigo"]) for e in plano["escolhidas"] if e["turma"]]
    escolhidas = [next(t for t in ts if t.turma == e["turma"]["turma"]).aulas
                  for ts, e in zip(horarios, [e for e in plano["escolhidas"] if e["turma"]])]
    assert not any(_choca(a, b) for i, a in enumerate(escolhidas) for b in escolhidas[i + 1:])
    assert "não reserva de vaga" in plano["explicacao"]


def test_choque_de_horario():
    seg = ({"dia": "segunda", "inicio": "14:00", "fim": "15:50"},)
    assert _choca(seg, ({"dia": "segunda", "inicio": "15:00", "fim": "16:50"},))
    assert not _choca(seg, ({"dia": "segunda", "inicio": "16:00", "fim": "17:50"},))
    assert not _choca(seg, ({"dia": "terça", "inicio": "14:00", "fim": "15:50"},))


def test_rotas_stateless(client):
    corpo = {"curriculo_id": "software-2024-2", "aprovadas": sorted(PRIMEIRO)}
    progresso = client.post("/grafo/progresso", json=corpo).json()
    assert progresso["o_que_te_trava"][0]["codigo"] == "FGA0158"
    r = client.post("/grafo/plano", json=corpo | {"max_creditos": 20})
    assert r.status_code == 200 and r.headers.get("cache-control", "").startswith("no-store")
    plano = r.json()
    assert plano["persistido_em_servidor"] is False and plano["enviado_llm_externo"] is False
    assert plano["creditos"] <= 20 and plano["fonte"]["doc_id"]
    assert client.post("/grafo/plano", json=corpo | {"max_creditos": 99}).status_code == 422
