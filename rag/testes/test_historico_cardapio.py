"""Histórico do cardápio estruturado em dados/cardapios/ (#98).

O `cardapio_semanal.json` guarda só a semana corrente e é sobrescrito a cada coleta. Cada
semana coletada também fica em `dados/cardapios/AAAA-MM-DD.json`, e é dali que saem as
perguntas sobre semanas anteriores e o critério de aceite da #54 (09/11/2026).
"""

import json
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

RAG = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAG))

from rumo_rag import config  # noqa: E402
from rumo_rag.agentes import ferramentas  # noqa: E402
from rumo_rag.coleta import __main__ as cli_coleta  # noqa: E402
from rumo_rag.coleta import cardapio, scraper  # noqa: E402

FIX = RAG / "testes" / "fixtures" / "cardapio_gama"
PDF = FIX / "Gama-Semana-02-31-8-a-6-9.pdf"
URL = "https://ru.unb.br/wp-content/uploads/2026/08/Gama-Semana-02-31-8-a-6-9.pdf"
HISTORICO_VERSIONADO = config.DADOS / "cardapios"


def _coleta_fixture():
    return scraper.coletar(date(2026, 9, 1), pdf_local=PDF, url_pdf=URL)


class TestGravacaoDoHistorico(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.semanal = Path(self.tmp.name) / "cardapio_semanal.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_salvar_semana_grava_corrente_e_historico_iguais(self):
        cardapio.salvar_semana_json(_coleta_fixture(), doc_id="F99", destino=self.semanal)
        hist = Path(self.tmp.name) / "cardapios" / "2026-08-31.json"
        self.assertTrue(hist.exists())
        self.assertEqual(hist.read_text(encoding="utf-8"), self.semanal.read_text(encoding="utf-8"))

    def test_semana_seguinte_nao_apaga_a_anterior(self):
        cardapio.salvar_semana_json(_coleta_fixture(), doc_id="F99", destino=self.semanal)
        outra = json.loads(self.semanal.read_text(encoding="utf-8"))
        outra["semana"] = {"inicio": "2026-09-07", "fim": "2026-09-13"}
        self.semanal.write_text(json.dumps(outra), encoding="utf-8")   # simula a coleta da semana seguinte
        dados = cardapio.ler_semana_da_data(date(2026, 9, 1), self.semanal)
        self.assertEqual(dados["semana"]["inicio"], "2026-08-31")

    def test_salvar_historico_nao_toca_no_semanal(self):
        self.semanal.write_text('{"semana": {"inicio": "2026-11-16", "fim": "2026-11-22"}}', encoding="utf-8")
        antes = self.semanal.read_text(encoding="utf-8")
        destino = cardapio.salvar_historico(_coleta_fixture(), "F99", self.semanal)
        self.assertEqual(destino.name, "2026-08-31.json")
        self.assertEqual(self.semanal.read_text(encoding="utf-8"), antes)

    def test_data_fora_de_qualquer_semana_devolve_none(self):
        cardapio.salvar_semana_json(_coleta_fixture(), doc_id="F99", destino=self.semanal)
        self.assertIsNone(cardapio.ler_semana_da_data(date(2026, 12, 25), self.semanal))


class TestHistoricoVersionado(unittest.TestCase):
    """O critério de aceite da #54 volta a ser reproduzível com o dado versionado."""

    def test_aceite_da_54_devolve_json_validado(self):
        with mock.patch("sys.stdout") as saida:
            codigo = cli_coleta.main(["cardapio", "--estruturado", "--data", "2026-11-09", "--refeicao", "almoco"])
        self.assertEqual(codigo, 0)
        r = json.loads("".join(c.args[0] for c in saida.write.call_args_list))
        cardapio.validar(r)
        self.assertEqual((r["data"], r["refeicao"]), ("2026-11-09", "almoco"))
        self.assertEqual({o["fonte"]["doc_id"] for c in r["compartimentos"] for o in c["opcoes"]}, {"F09"})

    def test_semana_09_11_bate_item_a_item_com_o_chunk_f09(self):
        chunks = [c for c in cardapio.carregar_chunks_cardapio(FIX / "chunks_f08_f09.jsonl") if c["doc_id"] == "F09"]
        antigo = {(e["data"], e["refeicao"]): e for e in map(cardapio.estruturar_chunk, chunks)}
        dados = json.loads((HISTORICO_VERSIONADO / "2026-11-09.json").read_text(encoding="utf-8"))
        novo = {(e["data"], e["refeicao"]): e for e in dados["refeicoes"]}
        self.assertEqual(set(novo), set(antigo))
        for chave in antigo:
            pratos = lambda e: [(c["titulo"], [o["nome"] for o in c["opcoes"]]) for c in e["compartimentos"]]  # noqa: E731
            self.assertEqual(pratos(novo[chave]), pratos(antigo[chave]), chave)

    def test_cada_semana_do_historico_tem_url_oficial_e_nome_pela_segunda(self):
        for arq in sorted(HISTORICO_VERSIONADO.glob("*.json")):
            dados = json.loads(arq.read_text(encoding="utf-8"))
            self.assertEqual(arq.stem, dados["semana"]["inicio"])
            self.assertEqual(date.fromisoformat(arq.stem).weekday(), 0, arq.name)
            self.assertTrue(dados["fonte"]["url"].startswith("https://ru.unb.br/"), arq.name)
            for r in dados["refeicoes"]:
                cardapio.validar(r)


class TestFerramentaUsaHistorico(unittest.TestCase):
    def setUp(self):
        cardapio.resetar_estado_sincronizacao()
        self.tmp = tempfile.TemporaryDirectory()
        semanal = Path(self.tmp.name) / "cardapio_semanal.json"
        shutil.copytree(HISTORICO_VERSIONADO, Path(self.tmp.name) / "cardapios")
        shutil.copy(HISTORICO_VERSIONADO / "2026-11-16.json", semanal)   # semana "corrente": 16/11
        self.patches = [mock.patch.object(config, "CARDAPIO_SEMANAL_JSON", semanal),
                        mock.patch.object(config, "CARDAPIO_AUTO_FETCH", True),
                        mock.patch.object(cardapio, "sincronizar_semana_atual",
                                          side_effect=AssertionError("foi ao site"))]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()
        cardapio.resetar_estado_sincronizacao()

    def test_semana_anterior_vem_do_historico_sem_ir_ao_site(self):
        res = ferramentas.cardapio_do_dia("2026-11-03", "jantar")
        self.assertTrue(res.sucesso)
        self.assertEqual(res.dados["sincronizacao"]["status"], "historico")
        self.assertEqual({f["doc_id"] for f in res.fontes}, {"F08"})

    def test_semana_corrente_continua_vindo_do_semanal(self):
        res = ferramentas.cardapio_do_dia("2026-11-18", "almoco")
        self.assertTrue(res.sucesso)
        self.assertEqual({f["doc_id"] for f in res.fontes}, {"F56"})


if __name__ == "__main__":
    unittest.main()
