"""Testes do Milton Proativo — cartão único determinístico com fonte (Issue #65)."""
from datetime import date

import pytest

from rumo_rag import proativo


def test_feriado_gera_cartao_com_fonte_do_calendario():
    res = proativo.gerar_cartao_proativo(
        data_referencia=date(2026, 11, 20),  # Consciência Negra (F57)
        hora="11:40",
        no_campus=True,
    )
    cartao = res["cartao"]
    assert cartao is not None
    assert cartao["tipo"] == "feriado"
    assert cartao["dispensavel"] is True
    assert "Consciência Negra" in cartao["mensagem"]
    assert cartao["fontes"]
    assert res["persistido_em_servidor"] is False
    assert res["enviado_llm_externo"] is False


def test_almoco_11h40_no_campus_mostra_cartao_com_trilha_e_fontes():
    res = proativo.gerar_cartao_proativo(
        data_referencia=date(2026, 11, 18),  # quarta-feira letiva na semana F56
        hora="11:40",
        trilha="vegano",
        no_campus=True,
    )
    cartao = res["cartao"]
    assert cartao is not None
    assert cartao["tipo"] == "ru_almoco"
    assert "Almoço" in cartao["titulo"]
    assert "vegetariana estrita" in cartao["mensagem"]
    docs = {f["doc_id"] for f in cartao["fontes"]}
    assert {"F03", "F56"} <= docs


def test_primeira_aula_manha_com_perfil_e_cafe_do_ru():
    res = proativo.gerar_cartao_proativo(
        data_referencia=date(2026, 11, 17),  # terça-feira letiva
        hora="07:30",
        perfil={
            "nome": "Aluno Sigiloso",
            "cpf": "123.456.789-00",
            "ira": 4.2,
            "aulas": [
                {
                    "dia": "terça-feira",
                    "horario": "10:00–11:50",
                    "codigo": "FGA0314",
                    "disciplina": "Testes de Software",
                    "sala": "I-10",
                }
            ],
        },
        no_campus=True,
    )
    cartao = res["cartao"]
    assert cartao is not None
    assert cartao["tipo"] == "proxima_aula"
    assert "10:00" in cartao["mensagem"]
    assert "I-10" in cartao["mensagem"]
    assert "Café da manhã" in cartao["mensagem"]
    assert "123.456.789-00" not in str(cartao)
    assert "Aluno Sigiloso" not in str(cartao)
    assert any(f["doc_id"] == "F03" for f in cartao["fontes"])


def test_sem_perfil_e_fora_de_janela_nao_quebra_e_retorna_sem_cartao():
    res = proativo.gerar_cartao_proativo(
        data_referencia=date(2026, 11, 18),
        hora="22:15",
        perfil=None,
        no_campus=False,
    )
    assert res["cartao"] is None
    assert res["motivo_sem_cartao"] == "sem_contexto_acionavel"


def test_dispensa_impede_retorno_do_mesmo_cartao_no_dia():
    primeiro = proativo.gerar_cartao_proativo(
        data_referencia=date(2026, 11, 18),
        hora="11:40",
        no_campus=True,
    )
    chave = primeiro["cartao"]["chave_dispensa"]
    segundo = proativo.gerar_cartao_proativo(
        data_referencia=date(2026, 11, 18),
        hora="11:45",
        no_campus=True,
        dispensados=[chave],
    )
    assert segundo["cartao"] is None


def test_hora_invalida_gera_erro_de_validacao():
    with pytest.raises(ValueError, match="Hora"):
        proativo.gerar_cartao_proativo(data_referencia=date(2026, 11, 18), hora="99:99")
