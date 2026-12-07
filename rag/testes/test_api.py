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


def test_saude_expoe_diagnostico_do_classificador_e_busca_hibrida(client):
    r = client.get("/saude")
    assert r.status_code == 200
    dados = r.json()
    assert "classificador" in dados
    assert dados["classificador"]["ativo"] is False
    assert dados["classificador"]["modelo"] is None
    assert isinstance(dados["busca_hibrida_disponivel"], bool)


def test_grafo_lista_curriculos_e_retorna_detalhe_completo(client):
    r_lista = client.get("/grafo")
    assert r_lista.status_code == 200
    lista = r_lista.json()
    assert lista["versao_schema"] == "2.0"
    assert lista["total_curriculos"] >= 8
    ids = {c["curriculo_id"] for c in lista["curriculos"]}
    assert {"software-2024-2", "software-2017-2024", "automotiva-2027", "energia-2024"} <= ids

    r_det = client.get("/grafo", params={"curriculo_id": "software-2024-2"})
    assert r_det.status_code == 200
    det = r_det.json()
    assert det["curriculo_id"] == "software-2024-2"
    assert det["cobertura_prerequisitos"] == "completa"
    assert det["gargalos"]
    assert det["caminho_critico"]
    assert any(o["curriculo_id"] == "software-2017-2024" for o in det["outras_vigencias"])

    r_404 = client.get("/grafo", params={"curriculo_id": "inexistente-9999"})
    assert r_404.status_code == 404


def test_grafo_progresso_stateless_com_ou_e_modo_so_comprovante(client):
    # Com aprovadas: MDS (FGA0312) abre Requisitos (FGA0313) e Testes (FGA0314, regra OU)
    r = client.post(
        "/grafo/progresso",
        json={
            "curriculo_id": "software-2024-2",
            "aprovadas": ["MAT0025", "CIC0004", "FGA0312"],
            "cursando": ["FGA0313"],
        },
    )
    assert r.status_code == 200
    dados = r.json()
    assert dados["persistido_em_servidor"] is False
    assert dados["enviado_llm_externo"] is False
    abertas = {d["codigo"] for d in dados["liberadas_confirmadas"]}
    assert {"MAT0026", "FGA0158", "FGA0314"} <= abertas
    assert "FGA0313" not in abertas  # já está em cursando
    assert dados["resumo"]["concluidas"] == 3
    assert dados["resumo"]["cursando"] == 1

    # Modo "só Comprovante" (sem histórico de aprovadas): não presume pré-requisitos
    r_comp = client.post(
        "/grafo/progresso",
        json={
            "curriculo_id": "software-2024-2",
            "aprovadas": [],
            "cursando": ["MAT0025"],
        },
    )
    assert r_comp.status_code == 200
    comp = r_comp.json()
    assert comp["aprovadas"] == []
    assert comp["liberadas_confirmadas"] == []
    assert any(d["codigo"] == "MAT0026" for d in comp["destrava_com_cursando"])


def test_turmas_filtra_por_codigo_dia_e_busca(client):
    r_cod = client.get("/turmas", params={"codigo": "FGA0314"})
    assert r_cod.status_code == 200
    dados = r_cod.json()
    assert dados["ano_periodo"] == "2026.2"
    assert dados["total_encontradas"] >= 1
    assert all(t["codigo"] == "FGA0314" for t in dados["turmas"])
    assert dados["fonte"]["doc_id"] == "F59"

    r_busca = client.get("/turmas", params={"busca": "Compiladores", "dia": "segunda"})
    assert r_busca.status_code == 200
    assert r_busca.json()["retornadas"] <= r_busca.json()["total_encontradas"]

    r_invalido = client.get("/turmas", params={"dia": "dia-invalido"})
    assert r_invalido.status_code == 422


def test_middleware_log_estruturado_json_sem_pii_e_request_id(client, caplog):
    import json
    import logging

    with caplog.at_level(logging.INFO, logger="rumo.api"):
        r = client.post(
            "/perguntar",
            headers={
                "X-Request-Id": "req-teste-001",
                "Authorization": "Bearer segredo-nao-logar",
            },
            json={
                "pergunta": "Quais os pré-requisitos de Testes de Software? CPF 123.456.789-00",
                "contexto": {
                    "campus": "gama",
                    "perfil": {"nome": "Fulano Secreto", "disciplinas": []},
                },
            },
        )
    assert r.status_code == 200
    assert r.headers.get("X-Request-Id") == "req-teste-001"

    logs_json = []
    for rec in caplog.records:
        msg = rec.getMessage()
        assert "segredo-nao-logar" not in msg
        assert "123.456.789-00" not in msg
        assert "Fulano Secreto" not in msg
        try:
            logs_json.append(json.loads(msg))
        except json.JSONDecodeError:
            pass

    assert any(
        ev.get("request_id") == "req-teste-001"
        and ev.get("path") == "/perguntar"
        and ev.get("status_code") == 200
        and ev.get("backend_efetivo") == "extrativo"
        and isinstance(ev.get("latencia_ms"), int)
        for ev in logs_json
    )


def test_proativo_endpoint_responde_cartao_com_fonte_e_dispensa(client):
    # 11h40 em dia letivo com cardápio oficial (18/11/2026 = quarta-feira, semana F56)
    r = client.post(
        "/proativo",
        json={
            "data": "2026-11-18",
            "hora": "11:40",
            "trilha": "vegano",
            "no_campus": True,
            "tempo_caminhada_ru_min": 6,
        },
    )
    assert r.status_code == 200
    dados = r.json()
    assert dados["persistido_em_servidor"] is False
    assert dados["enviado_llm_externo"] is False
    cartao = dados["cartao"]
    assert cartao is not None
    assert cartao["tipo"] == "ru_almoco"
    assert cartao["dispensavel"] is True
    assert "6 min" in cartao["mensagem"]
    assert {f["doc_id"] for f in cartao["fontes"]} >= {"F03", "F56"}

    # Ao dispensar a chave, o cartão não volta no mesmo dia
    r_disp = client.post(
        "/proativo",
        json={
            "data": "2026-11-18",
            "hora": "11:40",
            "trilha": "vegano",
            "no_campus": True,
            "dispensados": [cartao["chave_dispensa"]],
        },
    )
    assert r_disp.status_code == 200
    assert r_disp.json()["cartao"] is None


def test_pdf_corrompido_retorna_recusa_sem_erro_500(client):
    r = client.post(
        "/privacidade/extrair",
        content=b"%PDF-1.4 lixo corrompido",
        headers={"Content-Type": "application/pdf"},
    )
    assert r.status_code == 200
    dados = r.json()
    assert dados["sucesso"] is False
    assert dados["recusado"] is True
    assert dados["motivo"] == "pdf_invalido"
    assert dados["persistido_em_servidor"] is False


def test_perguntar_rejeita_apenas_espacos_com_422(client):
    r = client.post("/perguntar", json={"pergunta": "    "})
    assert r.status_code == 422


def test_grafo_curso_inexistente_retorna_404(client):
    r = client.get("/grafo", params={"curso": "medicina"})
    assert r.status_code == 404


def test_headers_seguranca_owasp_e_no_store_em_rotas_sensiveis(client):
    r_saude = client.get("/saude")
    assert r_saude.status_code == 200
    assert r_saude.headers.get("X-Content-Type-Options") == "nosniff"
    assert r_saude.headers.get("X-Frame-Options") == "DENY"
    assert r_saude.headers.get("Referrer-Policy") == "no-referrer"

    r_priv = client.get("/privacidade/documento")
    assert r_priv.status_code == 200
    assert r_priv.headers.get("Cache-Control") == "no-store"


def test_cardapio_atualizar_bloqueado_sem_token_configurado(client, monkeypatch):
    from rumo_rag import api

    monkeypatch.setattr(api, "TOKEN", "")
    r = client.post("/cardapio/atualizar")
    assert r.status_code == 403


def test_rate_limit_perguntar_retorna_429(client, monkeypatch):
    from rumo_rag import api

    api._RATE_BUCKETS.clear()
    monkeypatch.setattr(api, "_RATE_LIMIT_PERGUNTAR", 2)
    try:
        for _ in range(2):
            r = client.post(
                "/perguntar",
                headers={"X-Forwarded-For": "198.51.100.10"},
                json={"pergunta": "Quais os pré-requisitos de FGA0314?"},
            )
            assert r.status_code == 200
        r_bloqueado = client.post(
            "/perguntar",
            headers={"X-Forwarded-For": "198.51.100.10"},
            json={"pergunta": "Quais os pré-requisitos de FGA0314?"},
        )
        assert r_bloqueado.status_code == 429
        assert r_bloqueado.headers.get("Retry-After") == "60"
    finally:
        api._RATE_BUCKETS.clear()


def test_payload_json_gigante_retorna_413(client, monkeypatch):
    from rumo_rag import api

    monkeypatch.setattr(api, "_MAX_JSON_BYTES", 256)
    r = client.post(
        "/minha-semana",
        json={"perfil": {"lixo": "x" * 1000}},
    )
    assert r.status_code == 413

    # Também bloqueia streaming/chunked sem cabeçalho Content-Length
    def _gerador_chunked():
        yield b'{"perfil":{"lixo":"'
        for _ in range(20):
            yield b"x" * 50
        yield b'"}}'

    r_chunked = client.post(
        "/minha-semana",
        content=_gerador_chunked(),
        headers={"Content-Type": "application/json"},
    )
    assert r_chunked.status_code == 413


def test_pii_no_texto_da_pergunta_bloqueia_llm_externo(client, monkeypatch):
    from rumo_rag import api, config, geracao

    api._RATE_BUCKETS.clear()
    monkeypatch.setattr(config, "BACKEND", "openai")

    def _nao_deve_chamar(*_a, **_kw):
        raise AssertionError("LLM externo não pode ser chamado quando a pergunta contém PII")

    monkeypatch.setattr(geracao, "_gerar_openai", _nao_deve_chamar)
    r = client.post(
        "/perguntar",
        headers={"X-Forwarded-For": "198.51.100.20"},
        json={"pergunta": "Meu CPF é 123.456.789-00, qual o horário do RU?"},
    )
    assert r.status_code == 200
    assert r.json()["backend"] == "extrativo"


def test_token_global_protege_todas_as_rotas_exceto_raiz_e_saude(client, monkeypatch):
    from rumo_rag import api

    monkeypatch.setattr(api, "TOKEN", "segredo-global-rumo")
    auth = {"Authorization": "Bearer segredo-global-rumo"}

    # Rotas públicas permanecem acessíveis sem token
    assert client.get("/").status_code == 200
    assert client.get("/saude").status_code == 200

    # Demais rotas exigem Bearer token quando RUMO_API_TOKEN está definido
    for metodo, caminho, payload in (
        ("GET", "/grafo", None),
        ("GET", "/turmas?limite=2", None),
        ("GET", "/precos", None),
        ("GET", "/calendario", None),
        ("GET", "/privacidade/documento", None),
        ("POST", "/proativo", {"hora": "11:45", "no_campus": True}),
        ("POST", "/minha-semana", {"perfil": {}}),
        ("POST", "/perguntar", {"pergunta": "Quais os pré-requisitos de FGA0314?"}),
    ):
        r_sem = client.request(metodo, caminho, json=payload)
        assert r_sem.status_code == 401, f"{metodo} {caminho} deveria exigir token"
        r_com = client.request(metodo, caminho, json=payload, headers=auth)
        assert r_com.status_code == 200, f"{metodo} {caminho} deveria aceitar token válido"
