"""Tool calling estruturado para a ferramenta `grafo_fluxo` (issue #110).

Separa as duas metades do problema:

- **Interpretar linguagem natural** é papel do LLM (ou da interface): ele preenche os argumentos
  da ferramenta segundo o schema `GRAFO_FLUXO_TOOL` — em especial a lista `aprovadas`, que a
  heurística por regex (`GrafoCurricular._resolver_lista_aprovadas`, mask-first) só aproxima.
- **Resolver no grafo** continua determinístico: os argumentos validados vão direto para
  `grafo_fluxo(..., aprovadas=[...])` → `GrafoCurricular.resolver_itens_aprovadas`, sem regex.

O LLM nunca decide a resposta: só extrai parâmetros. Saída fora do schema é descartada e o
fluxo cai no caminho textual de sempre. No modo `extrativo` (offline) o LLM nem é chamado.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable

import jsonschema

from .. import geracao, privacidade

OPERACOES = (
    "prerequisitos",          # o que preciso antes de X
    "disciplinas_que_abrem",  # passei em A, B: o que libera
    "dependentes",            # o que depende de X
    "gargalos",               # disciplinas que mais travam o fluxo
    "caminho_critico",        # tempo mínimo para se formar
    "equivalencias",          # código antigo/novo de X
)

GRAFO_FLUXO_PARAMETROS: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["operacao"],
    "properties": {
        "operacao": {
            "type": "string",
            "enum": list(OPERACOES),
            "description": "Operação no grafo de pré-requisitos.",
        },
        "aprovadas": {
            "type": "array",
            "maxItems": 60,
            "items": {"type": "string", "minLength": 2, "maxLength": 120},
            "description": (
                "Disciplinas que o estudante diz já ter cursado/aprovado, uma por item, com o nome "
                "ou o código exatamente como ele escreveu (ex.: 'Cálculo 1', 'CIC0004')."
            ),
        },
        "disciplina_alvo": {
            "type": "string",
            "minLength": 2,
            "maxLength": 120,
            "description": "Disciplina sobre a qual se pergunta (pré-requisitos, dependentes, equivalências).",
        },
        "curso": {"type": "string", "maxLength": 60, "description": "Curso de engenharia, se citado."},
        "curriculo_id": {"type": "string", "maxLength": 60, "description": "Identificador do currículo, se conhecido."},
        "vigencia": {"type": "string", "maxLength": 20, "description": "Ano/semestre de ingresso, se citado (ex.: '2024/2')."},
    },
}

# Definição no formato de function calling (OpenAI/OpenRouter compatível).
GRAFO_FLUXO_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "grafo_fluxo",
        "description": (
            "Consulta determinística ao grafo curricular oficial das engenharias da FCTE/UnB: "
            "pré-requisitos, disciplinas liberadas por uma lista de aprovadas, dependentes, "
            "gargalos, caminho crítico e equivalências."
        ),
        "parameters": GRAFO_FLUXO_PARAMETROS,
    },
}

_VALIDADOR = jsonschema.Draft202012Validator(GRAFO_FLUXO_PARAMETROS)

# Só vale chamar o LLM quando a pergunta traz uma lista em linguagem livre para extrair.
_PEDE_LISTA = re.compile(
    r"passei|passando|aprovad[oa]s?|j[aá] (?:fiz|cursei|conclu[ií])|cursei|conclu[ií]|o que (?:isso )?abre|quais.*abre|libera",
    re.IGNORECASE,
)

INSTRUCOES_EXTRACAO = (
    "Você extrai parâmetros para a ferramenta grafo_fluxo do sistema RUmo (FCTE/UnB). "
    "Leia a pergunta do estudante e responda SOMENTE com um objeto JSON válido que siga este schema, "
    "sem texto antes ou depois:\n"
    f"{json.dumps(GRAFO_FLUXO_PARAMETROS, ensure_ascii=False)}\n"
    "Regras: copie os nomes das disciplinas como o estudante escreveu, um por item de `aprovadas`; "
    "não invente disciplinas, códigos nem curso; omita campos que a pergunta não traz; "
    "nunca inclua nome de pessoa, matrícula, CPF ou notas."
)


def validar_argumentos(dados: Any) -> dict[str, Any] | None:
    """Valida contra o schema e limpa os itens. None quando a saída não serve."""
    if not isinstance(dados, dict):
        return None
    try:
        _VALIDADOR.validate(dados)
    except jsonschema.ValidationError:
        return None
    limpo: dict[str, Any] = {"operacao": dados["operacao"]}
    if "aprovadas" in dados:
        itens: list[str] = []
        for item in dados["aprovadas"]:
            texto = " ".join(str(item).split())
            if texto and not privacidade.contem_pii_proibido(texto) and texto not in itens:
                itens.append(texto)
        limpo["aprovadas"] = itens
    for campo in ("disciplina_alvo", "curso", "curriculo_id", "vigencia"):
        valor = dados.get(campo)
        if isinstance(valor, str) and valor.strip():
            limpo[campo] = valor.strip()
    return limpo


def _primeiro_json(texto: str) -> Any:
    if not isinstance(texto, str):
        return None
    m = re.search(r"\{.*\}", texto, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except (ValueError, TypeError):
        return None


def extrair_argumentos_llm(
    pergunta: str,
    backend: str,
    despachar: Callable[[list[dict], str], str | None] | None = None,
) -> dict[str, Any] | None:
    """Pede ao LLM os argumentos da ferramenta. None no modo offline, em falha ou fora do schema."""
    if backend in ("extrativo", "", None) or not _PEDE_LISTA.search(pergunta or ""):
        return None
    despachar = despachar or geracao._despachar_llm
    msgs = [
        {"role": "system", "content": INSTRUCOES_EXTRACAO},
        {"role": "user", "content": pergunta},
    ]
    try:
        bruto = despachar(msgs, backend)
    except Exception:  # cota, rede ou modelo fora: segue o caminho textual
        return None
    return validar_argumentos(_primeiro_json(bruto or ""))


def sanitizar_aprovadas(itens: Any) -> list[str] | None:
    """`aprovadas` vindas da interface (perfil local ou seletor): só nomes/códigos de disciplina."""
    if itens is None:
        return None
    if not isinstance(itens, (list, tuple)):
        return None
    limpos: list[str] = []
    for item in itens[:150]:
        texto = " ".join(str(item).split())[:120]
        if len(texto) >= 2 and not privacidade.contem_pii_proibido(texto) and texto not in limpos:
            limpos.append(texto)
    return limpos


CONSULTA_CANONICA = {
    "prerequisitos": "quais os pré-requisitos de {alvo}",
    "dependentes": "o que depende de {alvo}",
    "equivalencias": "quais as equivalências de {alvo}",
    "gargalos": "quais disciplinas são gargalo",
    "caminho_critico": "qual o caminho crítico para se formar",
    "disciplinas_que_abrem": "o que abre",
}


def consulta_canonica(args: dict[str, Any]) -> str | None:
    """Pergunta-modelo para a operação extraída, usada só quando a original não foi reconhecida."""
    modelo = CONSULTA_CANONICA.get(args.get("operacao", ""))
    if not modelo:
        return None
    if "{alvo}" in modelo:
        if not args.get("disciplina_alvo"):
            return None
        return modelo.format(alvo=args["disciplina_alvo"])
    return modelo
