"""Testes da camada OfertaTurmas, ferramenta oferta_turmas e hidratação de minha_agenda (#56)."""
from __future__ import annotations

import pytest

from rumo_rag import geracao
from rumo_rag.agentes import ferramentas
from rumo_rag.agentes.orquestrador import Orquestrador
from rumo_rag.turmas import carregar_oferta_turmas


def test_carregar_oferta_turmas_fcte_2026_2():
    oferta = carregar_oferta_turmas()
    assert oferta.ano_periodo == "2026.2"
    assert len(oferta.turmas) == 228
    turmas_ts = oferta.por_codigo("FGA0314")
    assert [t.turma for t in turmas_ts] == ["01", "02"]
    assert turmas_ts[0].local == "FCTE - I10"
    assert turmas_ts[1].local == "FCTE - I6"


def test_oferta_turmas_sem_turma_especificada_reporta_todas_as_turmas():
    res = ferramentas.oferta_turmas("Que horas é a aula de Testes de Software?")
    assert res.sucesso is True
    assert res.recusado is False
    assert res.fontes[0]["doc_id"] == "F59"
    assert [t["turma"] for t in res.dados["turmas"]] == ["01", "02"]
    assert "Turma 01" in res.texto_base
    assert "Turma 02" in res.texto_base
    assert "FCTE - I10" in res.texto_base
    assert "FCTE - I6" in res.texto_base
    assert "08:00–09:50" in res.texto_base
    assert "10:00–11:50" in res.texto_base
    assert geracao.valores_sem_fonte(res.texto_base, res.trechos_evidencia) == []


def test_oferta_turmas_filtra_por_turma_equivalencia_sigla_e_typo_leve():
    # Filtro por turma específica
    res_t2 = ferramentas.oferta_turmas("Qual a sala da turma 02 de Testes de Software?", turma="2")
    assert res_t2.sucesso is True
    assert [t["turma"] for t in res_t2.dados["turmas"]] == ["02"]
    assert "FCTE - I6" in res_t2.texto_base
    assert "FCTE - I10" not in res_t2.texto_base

    # Resolução por código antigo equivalente (FGA0238 -> FGA0314)
    res_eq = ferramentas.oferta_turmas("Horário de FGA0238")
    assert res_eq.sucesso is True
    assert {t["codigo"] for t in res_eq.dados["turmas"]} == {"FGA0314"}

    # Resolução por sigla (MDS -> FGA0312)
    res_sigla = ferramentas.oferta_turmas("Que horas é a aula de MDS?")
    assert res_sigla.sucesso is True
    assert {t["codigo"] for t in res_sigla.dados["turmas"]} == {"FGA0312"}

    # Typo leve (singular "Teste de Software" -> "Testes de Software")
    res_typo = ferramentas.oferta_turmas("Que horas é a aula de Teste de Software?")
    assert res_typo.sucesso is True
    assert {t["codigo"] for t in res_typo.dados["turmas"]} == {"FGA0314"}


def test_oferta_turmas_recusa_disciplina_inexistente_e_faz_fallback_sem_disciplina():
    # Código explícito fora da oferta 2026.2 -> recusa honesta (sem cair no fluxograma via RAG)
    res_inex = ferramentas.oferta_turmas("Qual o horário de FGA9999?")
    assert res_inex.sucesso is False
    assert res_inex.recusado is True
    assert res_inex.dados["fallback_rag"] is False

    # Pergunta genérica sem disciplina -> permite fallback para RAG
    res_gen = ferramentas.oferta_turmas("Qual o horário de atendimento da secretaria?")
    assert res_gen.sucesso is False
    assert res_gen.recusado is True
    assert res_gen.dados["fallback_rag"] is True


def test_minha_agenda_hidrata_turmas_do_perfil_via_sigaa():
    perfil = {
        "turmas": [
            {"codigo": "FGA0314", "turma": "01"},
            "FGA0314-02",
        ]
    }
    res = ferramentas.minha_agenda("terça", perfil=perfil)
    assert res.sucesso is True
    assert res.dados["hidratado_sigaa"] is True
    assert res.fontes[0]["doc_id"] == "F59"
    assert len(res.dados["aulas"]) == 2
    assert res.dados["aulas"][0]["horario"] == "08:00–09:50"
    assert "FCTE - I10" in res.dados["aulas"][0]["sala"]
    assert res.dados["aulas"][1]["horario"] == "10:00–11:50"
    assert "FCTE - I6" in res.dados["aulas"][1]["sala"]
    assert geracao.valores_sem_fonte(res.texto_base, res.trechos_evidencia) == []

    # Dia sem aula nas turmas do perfil -> dia sem aula explícito (sem recusa ambígua)
    res_sexta = ferramentas.minha_agenda("sexta", perfil=perfil)
    assert res_sexta.sucesso is True
    assert res_sexta.recusado is False
    assert res_sexta.dados["dia_sem_aula"] is True
    assert res_sexta.dados["aulas"] == []
    assert "sem aula" in res_sexta.texto_base.lower() or "não tem aulas" in res_sexta.texto_base.lower()


def test_orquestrador_aciona_oferta_turmas_e_minha_agenda_hidratada():
    orq = Orquestrador()

    # Caso citado pelo Maycon: "Que horas é a aula de Testes de Software?"
    out_pub = orq.executar(
        "Que horas é a aula de Testes de Software?",
        backend="extrativo",
    )
    assert any(f.get("nome") == "oferta_turmas" for f in out_pub.get("ferramentas_usadas", []))
    assert out_pub["fontes_citadas"][0]["doc_id"] == "F59"
    assert "FCTE - I10" in out_pub["resposta"]
    assert "FCTE - I6" in out_pub["resposta"]
    vf = [e for e in out_pub["trace"] if e.get("etapa") == "validacao_factual"][0]
    assert all(r["aprovado_inicial"] and r["aprovado"] for r in vf["resultados"])
    assert out_pub["valores_sem_fonte"] == []

    # Agenda pessoal com perfil hidratado via SIGAA
    out_ag = orq.executar(
        "Quais são minhas aulas na terça?",
        backend="extrativo",
        perfil={"turmas": [{"codigo": "FGA0314", "turma": "01"}]},
    )
    assert any(f.get("nome") == "minha_agenda" for f in out_ag.get("ferramentas_usadas", []))
    assert "08:00–09:50" in out_ag["resposta"]
    assert "FCTE - I10" in out_ag["resposta"]
    vf_ag = [e for e in out_ag["trace"] if e.get("etapa") == "validacao_factual"][0]
    assert all(r["aprovado_inicial"] and r["aprovado"] for r in vf_ag["resultados"])
    assert out_ag["valores_sem_fonte"] == []
