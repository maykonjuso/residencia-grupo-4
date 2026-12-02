"""Testes da funcionalidade Minha Semana (#59): dia sem aula, alertas AI-first e contrato Grupo 09."""

from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

from rumo_rag import geracao, minha_semana
from rumo_rag.agentes import ferramentas
from rumo_rag.agentes.validador import avaliar_validacao
from rumo_rag.api import app


def test_minha_agenda_sem_perfil_recusa():
    res = ferramentas.minha_agenda("terca", perfil=None)
    assert res.sucesso is False
    assert res.recusado is True
    assert res.texto_base == geracao.RECUSA


def test_dia_sem_aula_explicito_e_validado():
    perfil = {
        "disciplinas": [
            {"codigo": "FGA0158", "turma": "01", "horario": "24M34", "sala": "S1"},
        ]
    }
    res = ferramentas.minha_agenda("sexta", perfil=perfil)
    assert res.sucesso is True
    assert res.recusado is False
    assert res.dados["dia_sem_aula"] is True
    assert res.dados["aulas"] == []
    assert "dia sem aula" in res.texto_base.lower()

    val = avaliar_validacao(res.texto_base, res.trechos_evidencia, res.fontes)
    assert val.aprovado is True
    assert val.valores_sem_fonte == []


def test_feriado_calendario_bloqueia_aulas_e_ru():
    perfil = {
        "disciplinas": [
            {"codigo": "FGA0158", "turma": "01", "horario": "6M12 6M34", "sala": "I10"},
        ]
    }
    # 2026-11-20 é sexta-feira e feriado nacional (Dia Nacional de Zumbi e da Consciência Negra)
    res = ferramentas.minha_agenda("sexta", perfil=perfil, data="2026-11-20")
    assert res.sucesso is True
    assert res.recusado is False
    assert res.dados["dia_sem_aula"] is True
    assert res.dados["aulas"] == []
    assert len(res.dados["aulas_cadastradas_no_dia"]) == 2
    assert res.dados["janelas_ru"] == []
    assert "feriado" in res.texto_base.lower()

    val = avaliar_validacao(res.texto_base, res.trechos_evidencia, res.fontes)
    assert val.aprovado is True
    assert val.valores_sem_fonte == []


def test_ponto_facultativo_mantem_aula_com_aviso():
    perfil = {
        "disciplinas": [
            {"codigo": "FGA0158", "turma": "01", "horario": "4M34", "sala": "I9"},
        ]
    }
    # 2026-10-28 é quarta-feira e ponto facultativo (Dia do Servidor Público)
    res = ferramentas.minha_agenda("quarta", perfil=perfil, data="2026-10-28")
    assert res.sucesso is True
    assert res.dados["dia_sem_aula"] is False
    assert len(res.dados["aulas"]) == 1
    assert any(i["tipo"] == "ponto_facultativo" for i in res.dados["insights"])
    assert "ponto facultativo" in res.texto_base.lower()

    val = avaliar_validacao(res.texto_base, res.trechos_evidencia, res.fontes)
    assert val.aprovado is True
    assert val.valores_sem_fonte == []


def test_janela_livre_cruza_com_ru_gama_e_nao_dispara_no_sabado():
    perfil = {
        "disciplinas": [
            {"codigo": "FGA0158", "turma": "01", "horario": "4M12 4M5 4T1", "sala": "I9"},
            {"codigo": "FGA0160", "turma": "01", "horario": "7M34 7T23", "sala": "I10"},
        ]
    }
    res_quarta = ferramentas.minha_agenda("quarta", perfil=perfil)
    assert res_quarta.sucesso is True
    assert len(res_quarta.dados["janelas_ru"]) == 1
    assert res_quarta.dados["janelas_ru"][0]["refeicao"] == "almoco"
    assert any(f["doc_id"] == "F03" for f in res_quarta.fontes)
    assert "ru gama" in res_quarta.texto_base.lower()
    assert "11h às 14h30" in res_quarta.texto_base

    val = avaliar_validacao(res_quarta.texto_base, res_quarta.trechos_evidencia, res_quarta.fontes)
    assert val.aprovado is True
    assert val.valores_sem_fonte == []

    # Sábado: RU Campus Gama não abre (F03 atende seg a sex)
    res_sabado = ferramentas.minha_agenda("sabado", perfil=perfil)
    assert res_sabado.sucesso is True
    assert res_sabado.dados["janelas_ru"] == []


def test_intervalo_apertado_predios_distintos_e_contrato_pendente():
    aulas = [
        {"codigo": "FGA0158", "horario": "08:00-09:50", "sala": "I10"},
        {"codigo": "FGA0160", "horario": "10:00-11:50", "sala": "S1"},
    ]

    # 1. Com resolvedor retornando prédios distintos -> alerta explícito
    aulas_dist, _, _, _ = minha_semana.coletar_aulas_dia(
        {"aulas": [{"dia": "quinta-feira", **a} for a in aulas]},
        "quinta-feira",
        resolvedor_sala=lambda s: {"predio": "UAC" if s == "I10" else "UED", "hash_mapa": f"/{s.lower()}"},
    )
    analise_dist = minha_semana.gerar_insights_dia("quinta-feira", aulas_dist)
    assert len(analise_dist["intervalos_apertados"]) == 1
    assert analise_dist["intervalos_apertados"][0]["predios_distintos"] is True
    assert "prédios diferentes" in analise_dist["intervalos_apertados"][0]["mensagem"].lower()

    # 2. Mesmo prédio confirmado -> sem alerta falso de prédios distintos
    aulas_mesmo, _, _, _ = minha_semana.coletar_aulas_dia(
        {"aulas": [{"dia": "quinta-feira", **a} for a in aulas]},
        "quinta-feira",
        resolvedor_sala=lambda s: {"predio": "UAC"},
    )
    analise_mesmo = minha_semana.gerar_insights_dia("quinta-feira", aulas_mesmo)
    assert analise_mesmo["intervalos_apertados"] == []

    # 3. Sem contrato conectado e salas diferentes -> sinaliza pendência sem inventar prédio
    aulas_sem, _, _, _ = minha_semana.coletar_aulas_dia(
        {"aulas": [{"dia": "quinta-feira", **a} for a in aulas]},
        "quinta-feira",
    )
    analise_sem = minha_semana.gerar_insights_dia("quinta-feira", aulas_sem)
    assert len(analise_sem["intervalos_apertados"]) == 1
    assert analise_sem["intervalos_apertados"][0]["predios_distintos"] is None
    assert "grupo 09 pendente" in analise_sem["intervalos_apertados"][0]["mensagem"].lower()


def test_calcular_horario_saida_conservador_sem_fabricar_rotas():
    assert minha_semana.calcular_horario_saida(10 * 60, None) is None
    assert minha_semana.calcular_horario_saida(10 * 60, -3) is None

    calc = minha_semana.calcular_horario_saida(10 * 60, 5.2, margem_seguranca_min=4)
    assert calc is not None
    assert calc["tempo_caminhada_min"] == 6
    assert calc["horario_saida"] == "09:50"
    assert calc["horario_saida_br"] == "9h50"
    assert calc["origem"] == "portaria"
    assert "portaria" in calc["suposicao_origem"].lower()
    assert calc["arredondado_a_favor"] is True

    aulas = [{"codigo": "FGA0158", "horario": "10:00-11:50", "sala": "I10", "inicio_min": 600, "fim_min": 710}]
    sem_rota = minha_semana.gerar_insights_dia("terça-feira", aulas)
    assert sem_rota["saida_recomendada"] is None

    com_rota = minha_semana.gerar_insights_dia("terça-feira", aulas, calculador_rota=lambda _o, _a: 6)
    assert com_rota["saida_recomendada"] is not None
    assert com_rota["saida_recomendada"]["horario_saida"] == "09:50"


def test_extrair_chamada_fluxo_minha_semana_e_data():
    chamada = ferramentas.extrair_chamada_fluxo(
        "qual é a minha semana?",
        {"data": "2026-11-19"},
    )
    assert chamada is not None
    nome, args = chamada
    assert nome == "minha_agenda"
    assert args["data"] == "2026-11-19"

    chamada_amanha = ferramentas.extrair_chamada_fluxo(
        "minhas aulas amanhã",
        {"data": "2026-11-19"},
    )
    assert chamada_amanha is not None
    assert chamada_amanha[1]["dia"] == "amanha"
    assert chamada_amanha[1]["data"] == "2026-11-20"


def test_endpoint_minha_semana_e_rota_raiz():
    client = TestClient(app)
    r_raiz = client.get("/")
    assert r_raiz.status_code == 200
    assert "/minha-semana" in r_raiz.json()["rotas"]

    r = client.post(
        "/minha-semana",
        json={
            "data": str(date(2026, 11, 20)),
            "perfil": {
                "cpf": "123.456.789-00",
                "disciplinas": [
                    {"codigo": "FGA0158", "turma": "01", "horario": "", "sala": ""},
                    {"codigo": "FGA0160", "turma": "01", "horario": "4M12 4M5", "sala": "I9"},
                ],
            },
        },
    )
    assert r.status_code == 200
    dados = r.json()
    assert dados["tem_perfil"] is True
    assert dados["persistido_em_servidor"] is False
    assert dados["enviado_llm_externo"] is False
    assert len(dados["dias"]) == 6
    por_dia = {d["dia"]: d for d in dados["dias"]}
    assert por_dia["quarta-feira"]["janelas_ru"][0]["refeicao"] == "almoco"
    assert por_dia["sexta-feira"]["dia_sem_aula"] is True
    assert por_dia["sábado"]["dia_sem_aula"] is True
    assert "123.456.789-00" not in str(dados)
