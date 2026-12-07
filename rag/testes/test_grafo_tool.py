"""Tool calling estruturado de `grafo_fluxo` (issue #110).

Compara a extração estruturada (contexto da interface ou LLM pelo schema) com o fallback textual
(regex mask-first) e garante que o Agente Validador continua aprovando as duas.
"""
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rumo_rag import api, config  # noqa: E402
from rumo_rag.agentes import ferramentas, grafo_tool  # noqa: E402
from rumo_rag.agentes.orquestrador import Orquestrador  # noqa: E402

PERGUNTA = "Passei em Cálculo 1 e Algoritmos e Programação de Computadores, o que abre?"


# ---------------------------------------------------------------- schema

def test_schema_tem_os_campos_da_issue_e_formato_de_function_calling():
    props = grafo_tool.GRAFO_FLUXO_TOOL["function"]["parameters"]["properties"]
    assert grafo_tool.GRAFO_FLUXO_TOOL["function"]["name"] == "grafo_fluxo"
    assert {"operacao", "aprovadas", "disciplina_alvo", "curso", "curriculo_id", "vigencia"} <= set(props)
    assert set(props["operacao"]["enum"]) == set(grafo_tool.OPERACOES)


@pytest.mark.parametrize("dados", [
    None, [], "texto", {}, {"operacao": "inventada"},
    {"operacao": "disciplinas_que_abrem", "aprovadas": "Cálculo 1"},
    {"operacao": "disciplinas_que_abrem", "extra": 1},
])
def test_saida_fora_do_schema_e_descartada(dados):
    assert grafo_tool.validar_argumentos(dados) is None


def test_validacao_limpa_espacos_duplicatas_e_dado_pessoal():
    args = grafo_tool.validar_argumentos({
        "operacao": "disciplinas_que_abrem",
        "aprovadas": ["  Cálculo 1 ", "Cálculo 1", "123.456.789-00", "CIC0004"],
    })
    assert args == {"operacao": "disciplinas_que_abrem", "aprovadas": ["Cálculo 1", "CIC0004"]}


# ---------------------------------------------------------------- extração pelo LLM

def _llm(resposta):
    chamadas = []

    def despachar(msgs, backend):
        chamadas.append((msgs, backend))
        return resposta

    return despachar, chamadas


def test_modo_extrativo_nunca_chama_o_llm():
    despachar, chamadas = _llm('{"operacao": "disciplinas_que_abrem"}')
    assert grafo_tool.extrair_argumentos_llm(PERGUNTA, "extrativo", despachar) is None
    assert chamadas == []


def test_pergunta_sem_lista_nao_gasta_cota():
    despachar, chamadas = _llm('{"operacao": "prerequisitos"}')
    assert grafo_tool.extrair_argumentos_llm("Quais os pré-requisitos de Cálculo 2?", "openai", despachar) is None
    assert chamadas == []


def test_llm_preenche_o_schema_mesmo_com_texto_em_volta():
    despachar, chamadas = _llm(
        'Claro! {"operacao": "disciplinas_que_abrem", "aprovadas": ["Cálculo 1", "Algoritmos e Programação de Computadores"]}'
    )
    args = grafo_tool.extrair_argumentos_llm(PERGUNTA, "openai", despachar)
    assert args["aprovadas"] == ["Cálculo 1", "Algoritmos e Programação de Computadores"]
    assert "grafo_fluxo" in chamadas[0][0][0]["content"] and chamadas[0][1] == "openai"


@pytest.mark.parametrize("resposta", ["não sei", '{"operacao": 3}', None])
def test_llm_com_saida_invalida_cai_no_caminho_textual(resposta):
    despachar, _ = _llm(resposta)
    assert grafo_tool.extrair_argumentos_llm(PERGUNTA, "openai", despachar) is None


def test_llm_que_falha_nao_derruba_a_consulta():
    def quebra(msgs, backend):
        raise TimeoutError("cota")
    assert grafo_tool.extrair_argumentos_llm(PERGUNTA, "openai", quebra) is None


# ---------------------------------------------------------------- estruturado × textual

def _aprovadas(chamada):
    nome, args = chamada
    assert nome == "grafo_fluxo"
    return set(ferramentas.grafo_fluxo(**args).dados["aprovadas"])


def test_contexto_estruturado_e_texto_chegam_as_mesmas_aprovadas():
    ctx_texto = {"backend": "extrativo"}
    textual = ferramentas.extrair_chamada_fluxo(PERGUNTA, ctx_texto)
    ctx_ui = {"backend": "extrativo", "aprovadas": ["MAT0025", "CIC0004"]}
    estruturada = ferramentas.extrair_chamada_fluxo("O que abre?", ctx_ui)
    assert _aprovadas(textual) == _aprovadas(estruturada) == {"MAT0025", "CIC0004"}
    assert ctx_texto["extracao_aprovadas"] == "texto" and ctx_ui["extracao_aprovadas"] == "contexto"


def test_llm_extrai_lista_que_o_regex_nao_separa(monkeypatch):
    # Lista com conversa no meio: o LLM entrega itens limpos e o grafo resolve sem regex.
    pergunta = "então, eu passei semestre passado em cálculo um né, e também APC e Introdução à Engenharia; o que isso abre pra mim?"
    resposta = json.dumps({"operacao": "disciplinas_que_abrem", "aprovadas": ["Cálculo 1", "CIC0004", "Introdução à Engenharia"]})
    monkeypatch.setattr(grafo_tool.geracao, "_despachar_llm", lambda msgs, backend: resposta)
    ctx = {"backend": "openai"}
    chamada = ferramentas.extrair_chamada_fluxo(pergunta, ctx)
    assert ctx["extracao_aprovadas"] == "llm"
    assert {"MAT0025", "CIC0004", "FGA0163"} <= _aprovadas(chamada)


def test_aprovadas_com_dado_pessoal_sao_descartadas_antes_do_grafo():
    assert grafo_tool.sanitizar_aprovadas(["MAT0025", "maria@unb.br", "x", 5]) == ["MAT0025"]
    assert grafo_tool.sanitizar_aprovadas(None) is None
    assert grafo_tool.sanitizar_aprovadas("MAT0025") is None


def test_operacao_do_llm_resgata_pergunta_que_as_regras_nao_reconhecem(monkeypatch):
    pergunta = "me fala aí o que eu tenho que ter feito pra poder pegar Cálculo 2"
    resposta = json.dumps({"operacao": "prerequisitos", "disciplina_alvo": "Cálculo 2"})
    monkeypatch.setattr(grafo_tool, "_PEDE_LISTA", grafo_tool.re.compile(r"pegar"))
    monkeypatch.setattr(grafo_tool.geracao, "_despachar_llm", lambda msgs, backend: resposta)
    ctx = {"backend": "openai"}
    nome, args = ferramentas.extrair_chamada_fluxo(pergunta, ctx)
    res = ferramentas.grafo_fluxo(**args)
    assert nome == "grafo_fluxo" and res.sucesso
    assert "MAT0025" in res.texto_base


# ---------------------------------------------------------------- validador e API

def test_validador_aprova_resposta_com_aprovadas_estruturadas():
    orq = Orquestrador()
    for kwargs in ({}, {"aprovadas": ["MAT0025", "CIC0004"]}):
        pergunta = PERGUNTA if not kwargs else "O que abre para mim?"
        r = orq.executar(pergunta, backend="extrativo", curso="Engenharia de Software", **kwargs)
        validacao = next(e for e in r["trace"] if e["etapa"] == "validacao_factual")
        assert all(v["aprovado"] for v in validacao["resultados"]), validacao
        assert "MAT0026" in (r.get("resposta_contrato") or r["resposta"])


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(config, "BUSCA", "bm25")
    monkeypatch.setattr(config, "BACKEND", "extrativo")
    monkeypatch.setattr(config, "USAR_D1", False)
    monkeypatch.setattr(api, "TOKEN", "")
    return TestClient(api.app)


def test_api_aceita_aprovadas_no_contexto_e_mostra_a_origem_no_trace(client):
    r = client.post("/perguntar?trace=true", json={
        "pergunta": "O que abre para mim?",
        "contexto": {"curso": "Engenharia de Software", "aprovadas": ["MAT0025", "CIC0004", "000.111.222-33"]},
    })
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["encontrou_base"] is True and "MAT0026" in corpo["resposta"]
    assert "000.111.222-33" not in json.dumps(corpo)
    execucoes = next(e for e in corpo["trace"]["etapas"] if e["etapa"] == "execucao_paralela")["execucoes"]
    ferramenta = next(x["ferramenta"] for x in execucoes if x["ferramenta"])
    assert ferramenta["nome"] == "grafo_fluxo" and ferramenta["extracao_aprovadas"] == "contexto"
    assert ferramenta["argumentos"]["aprovadas"] == ["MAT0025", "CIC0004"]


def test_api_recusa_lista_de_aprovadas_grande_demais(client):
    r = client.post("/perguntar", json={"pergunta": "O que abre?", "contexto": {"aprovadas": ["MAT0025"] * 151}})
    assert r.status_code == 422
