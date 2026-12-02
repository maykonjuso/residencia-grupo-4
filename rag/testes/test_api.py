"""Testes da API HTTP multiagente (contrato v1.0 #44 e entrypoint Vercel)."""
import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_RAG = Path(__file__).resolve().parents[1]
if str(_RAG) not in sys.path:
    sys.path.insert(0, str(_RAG))

from rumo_rag import api, config, geracao  # noqa: E402
from rumo_rag.coleta import cardapio  # noqa: E402

CHAVES_V1 = {
    "grupo",
    "resposta",
    "encontrou_base",
    "fontes",
    "valores_sem_fonte",
    "backend",
    "tempo_ms",
}
CHAVES_FONTE_V1 = {"n", "doc_id", "titulo", "orgao", "pagina", "coleta", "url"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(config, "BUSCA", "bm25")
    monkeypatch.setattr(config, "BACKEND", "extrativo")
    monkeypatch.setattr(config, "USAR_D1", False)
    monkeypatch.setattr(api, "TOKEN", "")
    orig_carregar = cardapio.carregar_semana_atual
    monkeypatch.setattr(
        cardapio,
        "carregar_semana_atual",
        lambda hoje=None, caminho=config.CARDAPIO_SEMANAL_JSON: orig_carregar(
            hoje=date(2026, 11, 20), caminho=config.CARDAPIO_SEMANAL_JSON
        ),
    )
    return TestClient(api.app)


def test_raiz_responde_status_multiagente(client):
    r = client.get("/")
    assert r.status_code == 200
    dados = r.json()
    assert dados["status"] == "ok"
    assert dados["multiagente"] is True
    assert "/perguntar" in dados["rotas"]
    assert "/saude" in dados["rotas"]


def test_saude_mantem_contrato_e_informa_multiagente(client):
    r = client.get("/saude")
    assert r.status_code == 200
    dados = r.json()
    for campo in ("status", "grupo", "busca", "backend", "token", "modelo", "chunks"):
        assert campo in dados
    assert dados["status"] == "ok"
    assert dados["grupo"] == "grupo04"
    assert dados["multiagente"] is True
    assert dados["agentes"] == [
        "Agente RU",
        "Agente Fluxo",
        "Agente Validador",
        "Sintetizador",
    ]
    assert dados["cardapio_semanal"] is True


def test_perguntar_criterio_issue_44_preserva_contrato_v1_estrito(client):
    r = client.post(
        "/perguntar",
        json={
            "pergunta": "Quais os pré-requisitos de Testes de Software?",
            "contexto": {"campus": "gama"},
            "max_trechos": 5,
        },
    )
    assert r.status_code == 200
    dados = r.json()
    assert set(dados.keys()) == CHAVES_V1
    assert "trace" not in dados
    assert dados["grupo"] == "grupo04"
    assert dados["encontrou_base"] is True
    assert dados["backend"] == "extrativo"
    assert isinstance(dados["tempo_ms"], int)
    assert dados["fontes"]
    for fonte in dados["fontes"]:
        assert set(fonte.keys()) == CHAVES_FONTE_V1
        assert isinstance(fonte["n"], int)
        assert isinstance(fonte["pagina"], int)


def test_perguntar_inclui_trace_quando_pedido_no_body_ou_query(client):
    r_body = client.post(
        "/perguntar",
        json={"pergunta": "Quais os pré-requisitos de Testes de Software?", "trace": True},
    )
    assert r_body.status_code == 200
    d_body = r_body.json()
    assert set(d_body.keys()) == CHAVES_V1 | {"trace"}
    assert {"subperguntas", "etapas", "interacoes", "degradado", "avisos"} <= set(
        d_body["trace"].keys()
    )

    r_query = client.post(
        "/perguntar?trace=true",
        json={"pergunta": "Quais os pré-requisitos de Testes de Software?"},
    )
    assert r_query.status_code == 200
    assert "trace" in r_query.json()


def test_perguntar_multiagente_composto_ru_e_fluxo(client):
    r = client.post(
        "/perguntar?trace=true",
        json={
            "pergunta": (
                "Qual o prato vegano do almoço de 20/11/2026? "
                "E quais os pré-requisitos de Testes de Software?"
            ),
            "contexto": {"campus": "gama", "data": "2026-11-20"},
            "max_trechos": 5,
        },
    )
    assert r.status_code == 200
    dados = r.json()
    assert dados["grupo"] == "grupo04"
    assert dados["encontrou_base"] is True
    docs = {f["doc_id"] for f in dados["fontes"]}
    assert "F56" in docs
    assert "F16" in docs
    ns = [f["n"] for f in dados["fontes"]]
    assert len(ns) == len(set(ns))
    import re
    citados = {int(n) for n in re.findall(r"\[(\d+)\]", dados["resposta"])}
    assert citados <= set(ns)
    assert len(dados["trace"]["subperguntas"]) == 2
    assert dados["trace"]["degradado"] is False


def test_perguntar_faz_fallback_para_extrativo_quando_llm_falha(client, monkeypatch):
    monkeypatch.setattr(config, "BACKEND", "openai")
    monkeypatch.setattr(
        geracao,
        "_gerar_openai",
        lambda msgs: (_ for _ in ()).throw(RuntimeError("OpenRouter indisponível")),
    )

    r = client.post(
        "/perguntar",
        json={"pergunta": "Quais os pré-requisitos de Testes de Software?"},
    )
    assert r.status_code == 200
    dados = r.json()
    assert dados["backend"] == "extrativo"
    assert dados["encontrou_base"] is True
    assert dados["fontes"]
    assert "OpenRouter" not in dados["resposta"]


def test_autenticacao_bearer_token(client, monkeypatch):
    monkeypatch.setattr(api, "TOKEN", "segredo-rumo-g4")

    sem = client.post("/perguntar", json={"pergunta": "Quanto custa o almoço?"})
    assert sem.status_code == 401

    errado = client.post(
        "/perguntar",
        json={"pergunta": "Quanto custa o almoço?"},
        headers={"Authorization": "Bearer errado"},
    )
    assert errado.status_code == 401

    ok = client.post(
        "/perguntar",
        json={"pergunta": "Quanto custa o almoço?"},
        headers={"Authorization": "Bearer segredo-rumo-g4"},
    )
    assert ok.status_code == 200
    assert ok.json()["grupo"] == "grupo04"


def test_entrypoint_vercel_expoe_app(client):
    entrypoint = _RAG / "api" / "index.py"
    spec = importlib.util.spec_from_file_location("vercel_api_index", entrypoint)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    assert mod.app is api.app
    vc_client = TestClient(mod.app)
    r = vc_client.get("/saude")
    assert r.status_code == 200
    assert r.json()["multiagente"] is True


def test_calendario_sem_d1_roteia_somente_fluxo_com_orgao_preenchido(client):
    r = client.post(
        "/perguntar?trace=true",
        json={"pergunta": "Tem aula no dia 20 de novembro?", "contexto": {"campus": "gama"}},
    )
    assert r.status_code == 200
    dados = r.json()
    assert set(dados.keys()) == CHAVES_V1 | {"trace"}
    assert dados["encontrou_base"] is True
    assert len(dados["fontes"]) == 1
    assert dados["fontes"][0]["doc_id"] == "F57"
    assert dados["fontes"][0]["orgao"]
    etapa_roteamento = next(e for e in dados["trace"]["etapas"] if e["etapa"] == "roteamento")
    assert len(etapa_roteamento["rotas"]) == 1
    assert etapa_roteamento["rotas"][0]["agentes"] == ["fluxo"]


def test_ru_com_hoje_em_feriado_nao_vaza_para_agente_fluxo(client):
    r = client.post(
        "/perguntar?trace=true",
        json={
            "pergunta": "O que tem no almoço hoje?",
            "contexto": {"campus": "gama", "data": "2026-11-20"},
        },
    )
    assert r.status_code == 200
    dados = r.json()
    assert set(dados.keys()) == CHAVES_V1 | {"trace"}
    assert dados["encontrou_base"] is True
    assert all(f["doc_id"] == "F56" for f in dados["fontes"])
    etapa_roteamento = next(e for e in dados["trace"]["etapas"] if e["etapa"] == "roteamento")
    assert len(etapa_roteamento["rotas"]) == 1
    assert etapa_roteamento["rotas"][0]["agentes"] == ["ru"]


def test_contrato_v1_validacao_pydantic_estrita(client):
    from pydantic import BaseModel, ConfigDict

    class FonteV1Estrita(BaseModel):
        model_config = ConfigDict(extra="forbid", strict=True)
        n: int
        doc_id: str
        titulo: str
        orgao: str
        pagina: int
        coleta: str
        url: str

    class RespostaV1Estrita(BaseModel):
        model_config = ConfigDict(extra="forbid", strict=True)
        grupo: str
        resposta: str
        encontrou_base: bool
        fontes: list[FonteV1Estrita]
        valores_sem_fonte: list[str]
        backend: str
        tempo_ms: int

    r = client.post(
        "/perguntar",
        json={"pergunta": "Quais os pré-requisitos de Testes de Software?", "contexto": {"campus": "gama"}},
    )
    assert r.status_code == 200
    modelo = RespostaV1Estrita.model_validate(r.json())
    assert modelo.grupo == "grupo04"
    assert modelo.encontrou_base is True


def test_perguntar_composta_com_hoje_e_contexto_data_devolve_duas_partes_e_citacoes_unicas(client):
    import re

    for data_ref, docs_esperados in (("2026-11-26", {"F16"}), ("2026-11-20", {"F56", "F16"})):
        r = client.post(
            "/perguntar?trace=true",
            json={
                "pergunta": "O que tem no almoço de hoje e quais os pré-requisitos de Testes de Software?",
                "contexto": {"campus": "gama", "data": data_ref},
            },
        )
        assert r.status_code == 200
        dados = r.json()
        assert set(dados.keys()) == CHAVES_V1 | {"trace"}

        assert len(dados["trace"]["subperguntas"]) == 2
        etapa_par = next(e for e in dados["trace"]["etapas"] if e["etapa"] == "execucao_paralela")
        assert len(etapa_par["execucoes"]) == 2
        assert [ex["agente"] for ex in etapa_par["execucoes"]] == ["ru", "fluxo"]
        assert "dia letivo regular" not in dados["resposta"]
        assert "26/11/2026 —" not in dados["resposta"]

        ns = [f["n"] for f in dados["fontes"]]
        assert len(ns) == len(set(ns)), f"n repetido em fontes: {dados['fontes']}"
        citados = {int(n) for n in re.findall(r"\[(\d+)\]", dados["resposta"])}
        assert citados and citados <= set(ns)
        assert docs_esperados <= {f["doc_id"] for f in dados["fontes"]}
