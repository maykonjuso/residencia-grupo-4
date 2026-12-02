"""CLI sem --agentes responde cardápio pela ferramenta do Agente RU (#94).

O cardápio não é indexado (vem de cardapio_semanal.json). Antes da correção, o caminho
padrão de `python -m rumo_rag perguntar` buscava no índice e respondia "o que tem no
almoço" com trechos que não eram cardápio.
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAG = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAG))

from rumo_rag import __main__ as cli  # noqa: E402
from rumo_rag import config, geracao  # noqa: E402
from rumo_rag.agentes import ferramentas  # noqa: E402
from rumo_rag.coleta import cardapio  # noqa: E402

from test_ferramentas import _escrever_semanal_f09  # noqa: E402

PERGUNTA = "O que tem no almoço de hoje?"


class TestCliCardapio(unittest.TestCase):
    def setUp(self):
        cardapio.resetar_estado_sincronizacao()
        self._tmp = tempfile.TemporaryDirectory()
        json_f09 = _escrever_semanal_f09(Path(self._tmp.name))   # semana 09/11 a 15/11/2026
        self._patches = [
            mock.patch.object(config, "CARDAPIO_AUTO_FETCH", False),
            mock.patch.object(config, "CARDAPIO_SEMANAL_JSON", json_f09),
            # se o caminho do cardápio falhar, a busca no índice não pode ser a resposta
            mock.patch.object(cli.indice, "decompor", side_effect=AssertionError("buscou no índice")),
            mock.patch.object(cli.indice, "buscar_com_subperguntas", side_effect=AssertionError("buscou no índice")),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        self._tmp.cleanup()
        cardapio.resetar_estado_sincronizacao()

    def test_responde_cardapio_da_data_citando_a_fonte_da_semana(self):
        r = cli.responder(PERGUNTA, "extrativo", data="2026-11-10")
        self.assertEqual(r["backend"], "cardapio_do_dia")
        self.assertIn("10/11/2026", r["resposta"])
        self.assertTrue(r["fontes_citadas"])
        self.assertEqual({f["doc_id"] for f in r["fontes_citadas"]}, {"F09"})
        self.assertTrue(all(f["url"] for f in r["fontes_citadas"]))
        self.assertFalse(r["sem_citacao"])

    def test_outra_data_muda_o_cardapio(self):
        r1 = cli.responder(PERGUNTA, "extrativo", data="2026-11-10")
        r2 = cli.responder(PERGUNTA, "extrativo", data="2026-11-12")
        self.assertIn("12/11/2026", r2["resposta"])
        self.assertNotEqual(r1["resposta"], r2["resposta"])

    def test_data_sem_cardapio_recusa_e_explica(self):
        r = cli.responder(PERGUNTA, "extrativo", data="2026-12-02")
        self.assertEqual(r["resposta"], geracao.RECUSA)
        self.assertEqual(r["fontes_citadas"], [])
        self.assertTrue(any("cardápio" in a for a in r["alertas"]))

    def test_imprimir_mostra_motivo_da_recusa(self):
        r = cli.responder(PERGUNTA, "extrativo", data="2026-12-02")
        with mock.patch("sys.stdout") as saida:
            cli.imprimir(r)
        texto = "".join(c.args[0] for c in saida.write.call_args_list)
        self.assertIn("Não há cardápio registrado", texto)


class TestCliCardapioNaoDesviaOutrasPerguntas(unittest.TestCase):
    def _responder_sem_indice(self, pergunta, **kw):
        with mock.patch.object(ferramentas, "cardapio_do_dia") as m_card, \
             mock.patch.object(ferramentas, "montar_prato") as m_prato, \
             mock.patch.object(cli.indice, "decompor", return_value=[pergunta]), \
             mock.patch.object(cli.indice, "buscar_com_subperguntas", return_value=[]), \
             mock.patch.object(cli.geracao, "gerar", return_value=geracao.RECUSA):
            cli.responder(pergunta, "extrativo", **kw)
        return m_card, m_prato

    def test_preco_do_almoco_continua_na_busca(self):
        m_card, m_prato = self._responder_sem_indice("Quanto custa o almoço?")
        m_card.assert_not_called()
        m_prato.assert_not_called()

    def test_eixo_fluxo_nao_consulta_cardapio(self):
        m_card, m_prato = self._responder_sem_indice(PERGUNTA, eixo="fluxo")
        m_card.assert_not_called()
        m_prato.assert_not_called()


if __name__ == "__main__":
    unittest.main()
