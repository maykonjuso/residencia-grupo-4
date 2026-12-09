"""Testes unitários para Local Tool Calling compatível com Groq/OpenAI."""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rumo_rag import agentes, geracao
from rumo_rag.agentes import tool_calling


class TestGroqLocalToolCalling(unittest.TestCase):
    def test_schemas_seguem_formato_groq_local_tool_calling(self):
        for eixo, lista in tool_calling.TOOLS_POR_EIXO.items():
            self.assertTrue(lista, f"Eixo {eixo} sem tools")
            for item in lista:
                self.assertEqual(item.get("type"), "function")
                fn = item.get("function") or {}
                self.assertTrue(fn.get("name"))
                self.assertTrue(fn.get("description"))
                params = fn.get("parameters") or {}
                self.assertEqual(params.get("type"), "object")
                self.assertIn("properties", params)

    def test_fluxo_seleciona_minha_agenda_sem_regex_e_respeita_lgpd(self):
        chamadas_llm: list[dict] = []

        def fake_groq(msgs, tools=None, tool_choice="auto", timeout=None):
            chamadas_llm.append({"msgs": msgs, "tools": tools, "tool_choice": tool_choice})
            return {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_agenda_1",
                        "type": "function",
                        "function": {
                            "name": "minha_agenda",
                            "arguments": json.dumps({"dia": "hoje"}),
                        },
                    }
                ],
            }

        ag = agentes.AgenteFluxo(modo="bm25")
        msg = agentes.Mensagem(
            remetente="Orquestrador",
            destinatario=ag.nome,
            conteudo="que disciplinas eu vou encarar hoje?",
            contexto={
                "backend": "openai",
                "data": "2026-12-07",
                "curso": "Engenharia de Software",
                "perfil": {
                    "aulas": [
                        {
                            "dia": "segunda",
                            "horario": "10:00-11:50",
                            "codigo": "FGA0208",
                            "turma": "01",
                            "nome": "Arquitetura e Desenho de Software",
                            "sala": "UAC · I1",
                        }
                    ]
                },
            },
        )
        with mock.patch.object(geracao, "gerar_openai_com_ferramentas", side_effect=fake_groq):
            resp = ag.executar(msg)

        # Apenas 1 chamada (seleção); LGPD impede enviar o retorno role="tool" com a grade ao LLM externo.
        self.assertEqual(len(chamadas_llm), 1)
        self.assertEqual(chamadas_llm[0]["tool_choice"], "auto")
        self.assertEqual(chamadas_llm[0]["tools"], tool_calling.TOOLS_FLUXO)
        prompt_enviado = json.dumps(chamadas_llm[0]["msgs"], ensure_ascii=False)
        self.assertNotIn("FGA0208", prompt_enviado)
        self.assertNotIn("Arquitetura", prompt_enviado)

        self.assertIn("FGA0208", resp.conteudo)
        self.assertIn("UAC · I1", resp.conteudo)
        self.assertEqual(msg.contexto["ferramenta_chamada"]["nome"], "minha_agenda")
        self.assertEqual(msg.contexto["ferramenta_chamada"]["selecao"], "tool_calling_llm")
        self.assertFalse(msg.contexto["ferramenta_chamada"]["redigido_por_llm"])

    def test_ru_executa_ciclo_completo_local_tool_calling_com_role_tool(self):
        chamadas_llm: list[dict] = []

        def fake_groq(msgs, tools=None, tool_choice="auto", timeout=None):
            chamadas_llm.append({"msgs": msgs, "tools": tools, "tool_choice": tool_choice})
            if len(chamadas_llm) == 1:
                return {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call_ru_1",
                            "type": "function",
                            "function": {
                                "name": "cardapio_do_dia",
                                "arguments": json.dumps({"data": "2026-11-09", "refeicao": "almoco"}),
                            },
                        }
                    ],
                }
            return {
                "role": "assistant",
                "content": "No almoço de 09/11/2026 há Soja refogada e salada. [1]",
            }

        ag = agentes.AgenteRU(modo="bm25")
        msg = agentes.Mensagem(
            remetente="Orquestrador",
            destinatario=ag.nome,
            conteudo="me diz o que vai rolar pra comer no almoço?",
            contexto={"backend": "openai", "data": "2026-11-09"},
        )
        with mock.patch.object(geracao, "gerar_openai_com_ferramentas", side_effect=fake_groq):
            resp = ag.executar(msg)

        self.assertEqual(len(chamadas_llm), 2)
        # Segunda chamada deve seguir exatamente o protocolo Groq: assistant(tool_calls) + role="tool".
        msgs_segunda = chamadas_llm[1]["msgs"]
        self.assertIsNone(chamadas_llm[1]["tools"])
        self.assertEqual(msgs_segunda[-2]["role"], "assistant")
        self.assertEqual(msgs_segunda[-2]["tool_calls"][0]["id"], "call_ru_1")
        self.assertEqual(msgs_segunda[-1]["role"], "tool")
        self.assertEqual(msgs_segunda[-1]["tool_call_id"], "call_ru_1")
        self.assertEqual(msgs_segunda[-1]["name"], "cardapio_do_dia")

        self.assertIn("Soja refogada", resp.conteudo)
        self.assertTrue(msg.contexto["ferramenta_chamada"]["redigido_por_llm"])
        self.assertEqual(msg.contexto["ferramenta_chamada"]["selecao"], "tool_calling_llm")

    def test_sem_tool_calls_segue_para_rag(self):
        with mock.patch.object(
            geracao,
            "gerar_openai_com_ferramentas",
            return_value={"role": "assistant", "content": "RAG"},
        ):
            sel = tool_calling.selecionar_ferramenta_groq("Quanto custa o RU?", "ru", {"data": "2026-12-07"})
        self.assertEqual(sel, ("nenhuma", {}, None))

    def test_falha_rede_retorna_none_para_fallback_deterministico(self):
        with mock.patch.object(
            geracao,
            "gerar_openai_com_ferramentas",
            side_effect=RuntimeError("timeout groq"),
        ):
            sel = tool_calling.selecionar_ferramenta_groq("quais matérias tenho hoje?", "fluxo", {"data": "2026-12-07"})
        self.assertIsNone(sel)

    def test_flag_env_desliga_tool_calling_llm(self):
        with mock.patch.dict(os.environ, {"RUMO_TOOL_CALLING_LLM": "0"}):
            with mock.patch.object(geracao, "gerar_openai_com_ferramentas") as m_groq:
                sel = tool_calling.selecionar_ferramenta_groq("quais matérias tenho hoje?", "fluxo", {})
        m_groq.assert_not_called()
        self.assertIsNone(sel)

    def test_nenhuma_aciona_rede_de_seguranca_do_extrator_para_cardapio(self):
        ag = agentes.AgenteRU(modo="bm25")
        msg = agentes.Mensagem(
            remetente="Orquestrador",
            destinatario=ag.nome,
            conteudo="qual o cardápio de hoje?",
            contexto={"backend": "openai", "data": "2026-11-09"},
        )
        with mock.patch.object(
            geracao,
            "gerar_openai_com_ferramentas",
            return_value={"role": "assistant", "content": "RAG"},
        ), mock.patch.object(
            geracao,
            "gerar_com_instrucoes",
            return_value="No almoço há Soja refogada. [1]",
        ):
            resp = ag.executar(msg)

        self.assertIn("Soja refogada", resp.conteudo)
        self.assertEqual(msg.contexto["ferramenta_chamada"]["nome"], "cardapio_do_dia")
        self.assertEqual(msg.contexto["ferramenta_chamada"]["selecao"], "regras")

    def test_selecao_usa_timeout_curto_configuravel(self):
        with mock.patch.object(
            geracao,
            "gerar_openai_com_ferramentas",
            return_value={"role": "assistant", "content": "RAG"},
        ) as m_groq:
            tool_calling.selecionar_ferramenta_groq("Quanto custa o RU?", "ru", {"data": "2026-12-07"})
            self.assertEqual(m_groq.call_args.kwargs["timeout"], 8.0)

        with mock.patch.dict(os.environ, {"RUMO_TOOL_CALLING_TIMEOUT": "3.5"}), mock.patch.object(
            geracao,
            "gerar_openai_com_ferramentas",
            return_value={"role": "assistant", "content": "RAG"},
        ) as m_groq:
            tool_calling.selecionar_ferramenta_groq("Quanto custa o RU?", "ru", {"data": "2026-12-07"})
            self.assertEqual(m_groq.call_args.kwargs["timeout"], 3.5)


if __name__ == "__main__":
    unittest.main()
