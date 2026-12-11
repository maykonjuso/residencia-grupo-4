"""Regras do RU na semana (minha_semana.regras_ru_semana): janelas x cardápio oficial x alergênicos."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rumo_rag.minha_semana import regras_ru_semana  # noqa: E402

CARDAPIO = {"fonte": {"doc_id": "F56", "url": "https://ru.unb.br/cardapio-gama/"}, "refeicoes": [
    {"data": "2026-11-16", "refeicao": "almoco", "compartimentos": [{"slot": "principal", "opcoes": [
        {"nome": "Frango com creme de milho", "alergenicos": ["leite"]}, {"nome": "Quibe de legumes", "alergenicos": ["gluten"]}]}]},
    {"data": "2026-11-17", "refeicao": "almoco", "compartimentos": [{"slot": "principal", "opcoes": [
        {"nome": "Peixe ao molho", "alergenicos": []}]}]},
]}
JANELA = {"tipo": "janela_ru", "refeicao": "almoco", "refeicao_rotulo": "Almoço", "janela_inicio_br": "12h", "janela_fim_br": "14h"}
DIAS = [
    {"dia": "segunda-feira", "data": "2026-11-16", "tem_aula": True, "insights": [JANELA]},
    {"dia": "terça-feira", "data": "2026-11-17", "tem_aula": True, "insights": []},
    {"dia": "quarta-feira", "data": "2026-11-18", "tem_aula": False, "insights": []},
]


def test_regras_cruzam_janela_cardapio_e_alergenicos():
    regras = regras_ru_semana(DIAS, CARDAPIO, ["Leite", "gluten"])
    seg, ter = regras
    assert seg["nivel"] == "alerta" and seg["opcoes_seguras"] == [] and seg["fonte"]["doc_id"] == "F56"
    assert ter["nivel"] == "atencao" and "não deixam janela" in ter["mensagem"]
    so_leite = regras_ru_semana(DIAS[:1], CARDAPIO, ["leite"])[0]
    assert so_leite["nivel"] == "info" and so_leite["opcoes_seguras"] == ["Quibe de legumes"]


def test_sem_cardapio_nao_supoe_nada():
    assert regras_ru_semana(DIAS, None) == []
