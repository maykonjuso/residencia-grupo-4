"""Local Tool Calling nativo compatível com a especificação da Groq / OpenAI.

Referência: https://console.groq.com/docs/tool-use/local-tool-calling

Fluxo implementado:
1. Envia ``messages`` + ``tools`` (JSON Schema) com ``tool_choice="auto"`` ao provedor
   OpenAI-compatible (Groq) — sem incluir dados pessoais do ``perfil`` no prompt.
2. Quando o modelo retorna ``tool_calls``, valida o nome e os argumentos da ferramenta
   e devolve a chamada normalizada para execução local determinística no servidor.
3. Para ferramentas sem dados pessoais, anexa a mensagem do assistente (``tool_calls``)
   e o retorno ``role: "tool"`` (``tool_call_id``) e faz a segunda chamada ao LLM para
   sintetizar a resposta final com citações ``[n]`` e guardiões factuais.
4. Para ``minha_agenda`` (LGPD), a execução para no passo local: o resultado com a grade
   do estudante nunca é enviado de volta ao LLM externo.
5. Em modo ``extrativo``/offline ou falha de rede, retorna ``None`` para que o agente
   use o extrator determinístico local como fallback.
"""

from __future__ import annotations

import json
import os
import time
from datetime import date, timedelta
from typing import Any

from .. import geracao, privacidade
from . import grafo_tool

TOOLS_FLUXO: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "minha_agenda",
            "description": (
                "Consulta a agenda ou grade pessoal de aulas do estudante (quais matérias, disciplinas "
                "ou aulas o estudante tem hoje, amanhã, na semana ou em um dia específico, horários, "
                "salas e alertas de janela do RU/feriados). Use SEMPRE que a pergunta for sobre as "
                "aulas/matérias que o estudante TEM em determinado dia ou sobre sua própria grade."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "dia": {
                        "type": "string",
                        "description": (
                            "Dia consultado: 'hoje', 'amanha' ou dia da semana em português "
                            "('segunda', 'terca', 'quarta', 'quinta', 'sexta', 'sabado')."
                        ),
                    },
                },
                "required": ["dia"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "oferta_turmas",
            "description": (
                "Consulta a oferta pública oficial de turmas 2026.2 da FCTE/UnB no SIGAA "
                "(professores/docentes, horários, salas, vagas ou turmas ofertadas de uma disciplina)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "consulta": {
                        "type": "string",
                        "description": "Nome ou código da disciplina consultada na oferta do SIGAA.",
                    },
                    "codigo": {
                        "type": "string",
                        "description": "Código SIGAA da disciplina, se citado (ex.: 'FGA0314').",
                    },
                    "turma": {
                        "type": "string",
                        "description": "Número da turma, se citado (ex.: '01').",
                    },
                    "dia": {
                        "type": "string",
                        "description": "Dia da semana filtrado, se citado.",
                    },
                },
                "required": ["consulta"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "grafo_fluxo",
            "description": (
                "Consulta determinística ao grafo curricular oficial das engenharias da FCTE/UnB: "
                "pré-requisitos de uma disciplina, disciplinas que dependem dela, gargalos, caminho "
                "crítico, equivalências ou quais disciplinas ficam liberadas após aprovação em uma "
                "lista de matérias. NÃO use para perguntar quais aulas/matérias o estudante tem hoje."
            ),
            "parameters": grafo_tool.GRAFO_FLUXO_PARAMETROS,
        },
    },
]

TOOLS_RU: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "cardapio_do_dia",
            "description": (
                "Consulta o cardápio oficial do Restaurante Universitário (RU) do Campus Gama "
                "(pratos principais, saladas, opções vegetarianas/veganas, alergênicos) para uma "
                "data e refeição. NÃO use para perguntas exclusivamente sobre preço/valor das refeições."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "data": {
                        "type": "string",
                        "description": "'hoje', 'amanha', 'semana', dia da semana ou data YYYY-MM-DD.",
                    },
                    "refeicao": {
                        "type": "string",
                        "enum": ["cafe_da_manha", "almoco", "jantar", "todas"],
                        "description": "Refeição desejada.",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "montar_prato",
            "description": (
                "Monta uma sugestão de prato no RU Campus Gama respeitando trilha alimentar "
                "(vegano, vegetariano/ovolacto) e/ou restrições de alergênicos (leite/lactose, "
                "glúten, soja, ovo, amendoim, etc.)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "data": {
                        "type": "string",
                        "description": "'hoje', 'amanha', dia da semana ou data YYYY-MM-DD.",
                    },
                    "refeicao": {
                        "type": "string",
                        "enum": ["cafe_da_manha", "almoco", "jantar"],
                        "description": "Refeição desejada (padrão: almoco).",
                    },
                    "restricoes": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "Lista de restrições alimentares/alergênicos citadas pelo estudante "
                            "(ex.: ['vegano', 'sem lactose', 'sem gluten'])."
                        ),
                    },
                },
                "required": [],
            },
        },
    },
]

TOOLS_POR_EIXO: dict[str, list[dict[str, Any]]] = {
    "fluxo": TOOLS_FLUXO,
    "ru": TOOLS_RU,
}

_FERRAMENTAS_VALIDAS_POR_EIXO: dict[str, frozenset[str]] = {
    eixo: frozenset(t["function"]["name"] for t in lista)
    for eixo, lista in TOOLS_POR_EIXO.items()
}


def tool_calling_ativo() -> bool:
    """Controla se o Local Tool Calling via LLM está habilitado (padrão: ativo)."""
    return os.environ.get("RUMO_TOOL_CALLING_LLM", "1").strip().lower() not in {"0", "false", "nao", "off"}


def timeout_selecao() -> float:
    """Timeout curto (padrão 8 s) dedicado à etapa de seleção de ferramenta."""
    bruto = os.environ.get("RUMO_TOOL_CALLING_TIMEOUT", "8").strip()
    try:
        valor = float(bruto)
        return valor if valor > 0 else 8.0
    except ValueError:
        return 8.0


def _prompt_selecao(eixo: str, contexto: dict[str, Any]) -> str:
    data_ref = str(contexto.get("data") or date.today().isoformat())
    curso = str(contexto.get("curso") or "").strip()
    perfil = contexto.get("perfil")
    tem_perfil = bool(
        isinstance(perfil, dict)
        and (perfil.get("aulas") or perfil.get("turmas") or perfil.get("disciplinas"))
    )
    linhas = [
        "Você é o seletor de ferramentas locais do sistema RUmo (FCTE/UnB).",
        f"Data de referência (hoje): {data_ref}.",
    ]
    if curso:
        linhas.append(f"Curso informado pelo estudante: {curso}.")
    if eixo == "fluxo":
        linhas.append(
            f"O estudante possui grade pessoal cadastrada localmente: {'sim' if tem_perfil else 'não'}."
        )
        linhas.append(
            "Regras:\n"
            "- Se o estudante perguntar quais aulas, matérias ou disciplinas ELE TEM hoje, amanhã, "
            "em um dia específico ou na sua grade/semana, chame `minha_agenda`.\n"
            "- Se perguntar sobre oferta de turmas 2026.2 (horários, professores, salas, vagas de uma disciplina), "
            "chame `oferta_turmas`.\n"
            "- Se perguntar sobre pré-requisitos, dependentes, gargalos, caminho crítico, equivalências "
            "ou disciplinas liberadas por matérias já aprovadas, chame `grafo_fluxo`.\n"
            "- Se a pergunta for sobre normas gerais, regulamentos, trancamento, estágio, TCC ou algo "
            "que nenhuma ferramenta cobre, NÃO chame nenhuma ferramenta (responda apenas 'RAG')."
        )
    else:
        linhas.append(
            "Regras:\n"
            "- Se o estudante perguntar sobre o cardápio (o que tem para comer, pratos, saladas, "
            "alergênicos de um dia/refeição), chame `cardapio_do_dia`.\n"
            "- Se pedir para montar um prato com restrições (vegano, vegetariano, sem leite/glúten, etc.), "
            "chame `montar_prato`.\n"
            "- Se a pergunta for APENAS sobre preços, valores, grupos de acesso, gratuidade, horários "
            "de funcionamento ou regras gerais do RU, NÃO chame nenhuma ferramenta (responda apenas 'RAG')."
        )
    return "\n".join(linhas)


def _normalizar_argumentos(
    nome_ferr: str,
    raw_args: dict[str, Any],
    pergunta: str,
    contexto: dict[str, Any],
) -> dict[str, Any] | None:
    """Converte e valida os argumentos devolvidos pelo LLM para a assinatura local."""
    if nome_ferr == "minha_agenda":
        dia_arg = str(raw_args.get("dia") or "hoje").strip().lower()
        data_arg = str(contexto["data"]) if contexto.get("data") else None
        if dia_arg in {"amanha", "amanhã"} and data_arg:
            try:
                data_arg = (date.fromisoformat(data_arg) + timedelta(days=1)).isoformat()
            except ValueError:
                pass
        args: dict[str, Any] = {
            "dia": dia_arg,
            "perfil": privacidade.sanitizar_perfil_contexto(contexto.get("perfil")),
        }
        if data_arg:
            args["data"] = data_arg
        return args

    if nome_ferr == "oferta_turmas":
        consulta = str(raw_args.get("consulta") or pergunta).strip()
        args = {"consulta": consulta}
        for campo in ("codigo", "turma", "dia"):
            val = raw_args.get(campo)
            if isinstance(val, str) and val.strip():
                args[campo] = val.strip()
        return args

    if nome_ferr == "grafo_fluxo":
        validado = grafo_tool.validar_argumentos(raw_args)
        if validado is None:
            return None
        canonica = grafo_tool.consulta_canonica(validado) or pergunta
        args = {"consulta": canonica}
        curso = validado.get("curso") or contexto.get("curso")
        if curso:
            args["curso"] = str(curso)
        curriculo_id = validado.get("curriculo_id") or contexto.get("curriculo_id")
        if curriculo_id:
            args["curriculo_id"] = str(curriculo_id)
        vigencia = validado.get("vigencia") or contexto.get("vigencia")
        if vigencia:
            args["vigencia"] = str(vigencia)
        if validado.get("operacao") == "disciplinas_que_abrem":
            aprovadas = validado.get("aprovadas") or grafo_tool.sanitizar_aprovadas(contexto.get("aprovadas"))
            if aprovadas:
                args["aprovadas"] = list(aprovadas)
                contexto["extracao_aprovadas"] = "llm" if validado.get("aprovadas") else "contexto"
        return args

    if nome_ferr == "cardapio_do_dia":
        args = {}
        data_val = raw_args.get("data") or contexto.get("data")
        if data_val:
            args["data"] = str(data_val)
        ref = raw_args.get("refeicao")
        if isinstance(ref, str) and ref.strip() and ref != "todas":
            args["refeicao"] = ref.strip()
        return args

    if nome_ferr == "montar_prato":
        args = {}
        data_val = raw_args.get("data") or contexto.get("data")
        if data_val:
            args["data"] = str(data_val)
        ref = raw_args.get("refeicao")
        if isinstance(ref, str) and ref.strip():
            args["refeicao"] = ref.strip()
        restr = raw_args.get("restricoes")
        if isinstance(restr, list):
            limpas = [str(x).strip() for x in restr if str(x).strip()]
            if limpas:
                args["restricoes"] = limpas
        return args

    return None


def selecionar_ferramenta_groq(
    pergunta: str,
    eixo: str,
    contexto: dict[str, Any],
) -> tuple[str, dict[str, Any], dict[str, Any] | None] | None:
    """Executa o passo inicial do Groq Local Tool Calling (``tools`` + ``tool_choice="auto"``).

    Retornos possíveis:
    - ``(nome_ferr, args_normalizados, sessao)``: o modelo requisitou uma ferramenta local válida.
    - ``("nenhuma", {}, None)``: o modelo respondeu sem ``tool_calls`` (seguir para RAG).
    - ``None``: tool calling indisponível ou falhou (aplicar fallback determinístico).
    """
    tools = TOOLS_POR_EIXO.get(eixo)
    if not tools or not tool_calling_ativo():
        return None

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": _prompt_selecao(eixo, contexto)},
        {"role": "user", "content": pergunta},
    ]
    try:
        response_message = geracao.gerar_openai_com_ferramentas(
            messages,
            tools=tools,
            tool_choice="auto",
            timeout=timeout_selecao(),
        )
    except Exception:
        return None

    if not isinstance(response_message, dict):
        return None

    tool_calls = response_message.get("tool_calls") or []
    if not tool_calls:
        return ("nenhuma", {}, None)

    validas = _FERRAMENTAS_VALIDAS_POR_EIXO.get(eixo, frozenset())
    for tc in tool_calls:
        if not isinstance(tc, dict):
            continue
        fn = tc.get("function") or {}
        nome_ferr = str(fn.get("name") or "").strip()
        if nome_ferr not in validas:
            continue
        raw_str = fn.get("arguments") or "{}"
        try:
            raw_args = json.loads(raw_str) if isinstance(raw_str, str) else dict(raw_str)
        except Exception:
            continue
        if not isinstance(raw_args, dict):
            continue
        args_norm = _normalizar_argumentos(nome_ferr, raw_args, pergunta, contexto)
        if args_norm is None:
            continue
        assistant_msg = {
            "role": "assistant",
            "content": response_message.get("content") or "",
            "tool_calls": [tc],
        }
        sessao = {
            "messages": list(messages),
            "assistant_message": assistant_msg,
            "tool_call_id": str(tc.get("id") or f"call_{nome_ferr}"),
            "name": nome_ferr,
        }
        return (nome_ferr, args_norm, sessao)

    return None


def redigir_resposta_tool_calling(
    sessao: dict[str, Any],
    res: Any,
    instrucoes_agente: str,
) -> tuple[str, float, list[str], bool]:
    """Completa o ciclo do Groq Local Tool Calling anexando ``role: "tool"`` e sintetizando."""
    from . import ferramentas

    alertas = list(res.alertas)
    if res.ferramenta in ferramentas.FERRAMENTAS_DADOS_PESSOAIS:
        alertas.append(
            "Dados do perfil do estudante não são enviados a LLM externo; resposta determinística preservada."
        )
        return res.texto_base, 0.0, alertas, False
    if res.recusado or not res.trechos_evidencia:
        return res.texto_base, 0.0, alertas, False

    payload_tool = json.dumps(
        {
            "ferramenta": res.ferramenta,
            "sintese_oficial": res.texto_base,
            "trechos": [
                {"n": i, "doc_id": t.get("doc_id", ""), "titulo": t.get("titulo", ""), "texto": t.get("texto", "")}
                for i, t in enumerate(res.trechos_evidencia, start=1)
            ],
        },
        ensure_ascii=False,
    )
    messages = list(sessao["messages"])
    messages[0] = {
        "role": "system",
        "content": (
            f"{instrucoes_agente}\n\n"
            "Redija a resposta final em português com base EXCLUSIVA no retorno da ferramenta (`role: tool`).\n"
            "- Cite [1] (ou [n] correspondente aos trechos) ao final de cada afirmação ou item.\n"
            "- Nunca invente pratos, alergênicos, preços, horários, códigos ou disciplinas.\n"
            "- Preserve avisos de incerteza ('ligação tracejada' / 'confirme no SIGAA') e vigência."
        ),
    }
    messages.append(sessao["assistant_message"])
    messages.append({
        "tool_call_id": sessao["tool_call_id"],
        "role": "tool",
        "name": sessao["name"],
        "content": payload_tool,
    })

    t0 = time.monotonic()
    try:
        msg_final = geracao.gerar_openai_com_ferramentas(messages)
        texto = str(msg_final.get("content") or "").strip()
    except Exception as exc:
        alertas.append(f"Redação via LLM falhou ({type(exc).__name__}); exibindo saída determinística da ferramenta.")
        return res.texto_base, 0.0, alertas, False

    duracao = round(time.monotonic() - t0, 3)
    if not texto or geracao.eh_recusa(texto):
        return res.texto_base, duracao, alertas, False

    if "confirme no sigaa" in res.texto_base.lower() and "sigaa" not in texto.lower():
        texto += " Confirme no SIGAA. [1]"

    if res.ferramenta == "grafo_fluxo":
        violacoes = ferramentas._validar_redacao_grafo(texto, res)
        if violacoes:
            alertas.append(
                f"Redação da LLM omitiu ou contrariou dados do grafo ({', '.join(violacoes)}); "
                "exibindo saída determinística da ferramenta."
            )
            return res.texto_base, duracao, alertas, False

    return texto, duracao, alertas, True
