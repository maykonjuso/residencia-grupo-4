"""Datas de prova do plano de ensino (rumo_rag/plano_ensino.py): em memória, sem PII nem LLM."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from rumo_rag import api, plano_ensino  # noqa: E402
from test_privacidade_documentos import _gerar_pdf_sintetico_bytes  # noqa: E402

PLANO = [
    "FGA0158 - Orientacao a Objetos - Plano de Ensino 2026.2",
    "Professor: contato prof.fulano@unb.br, prova P1 em 15/09",
    "Semana 6 - P1 (15/09/2026): conteudo das semanas 1 a 5",
    "Semana 9 - Entrega do trabalho 1 ate 10 de outubro",
    "Semana 12 - P2 em 05/11",
    "Semana 15 - Prova substitutiva: 03/12/2026",
    "Semana 16 - Seminarios finais 10/12",
    "Aula 31/02 cancelada",
]


def test_extrai_provas_e_entregas_sem_linha_com_contato():
    datas = plano_ensino.extrair_datas("\n".join(PLANO), 2026)
    assert datas == [
        {"data": "2026-09-15", "rotulo": "Prova 1"},
        {"data": "2026-10-10", "rotulo": "Entrega de trabalho"},
        {"data": "2026-11-05", "rotulo": "Prova 2"},
        {"data": "2026-12-03", "rotulo": "Prova substitutiva"},
        {"data": "2026-12-10", "rotulo": "Seminário"},
    ]


def test_rota_le_o_pdf_em_memoria():
    c = TestClient(api.app)
    r = c.post("/privacidade/plano-ensino", content=_gerar_pdf_sintetico_bytes(PLANO),
               headers={"Content-Type": "application/pdf"})
    assert r.status_code == 200 and r.headers.get("cache-control", "").startswith("no-store")
    dados = r.json()
    assert dados["codigo_disciplina"] == "FGA0158" and len(dados["datas"]) == 5
    assert dados["persistido_em_servidor"] is False and dados["enviado_llm_externo"] is False
    assert "unb.br" not in r.text
    assert c.post("/privacidade/plano-ensino", content=b"nao e pdf").json()["sucesso"] is False
