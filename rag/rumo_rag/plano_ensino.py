"""Datas de prova e entrega a partir do plano de ensino em PDF (RF01, fluxo de disciplinas).

Mesmo regime do Comprovante de Matrícula (privacidade.py, #59): o PDF é lido em memória, nada vai
para disco, banco ou LLM (RNF02, RNF06), e a resposta só traz data, rótulo da avaliação e o código
da disciplina. Trechos com e-mail, telefone, matrícula ou CPF são descartados (o plano costuma ter o
contato do docente). Extração por regras: o aluno confere antes de pôr na agenda.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date
from typing import Any

from . import privacidade

MESES = {"janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7,
         "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}

_DATA_NUM_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b")
_DATA_EXT_RE = re.compile(r"\b(\d{1,2})\s+de\s+(" + "|".join(MESES) + r")(?:\s+de\s+(\d{4}))?\b")
# Ordem importa: o primeiro que casar dá o rótulo.
_TIPOS = [
    (re.compile(r"\b(?:p|prova)\s*([1-4])\b"), lambda m: f"Prova {m.group(1)}"),
    (re.compile(r"\bprova\s+final\b|\bexame\s+final\b"), lambda m: "Prova final"),
    (re.compile(r"\b(?:prova|avaliacao)\s+substitutiva\b|\bsubstitutiva\b"), lambda m: "Prova substitutiva"),
    (re.compile(r"\bprova\b|\bavaliacao\s+(?:escrita|individual)\b"), lambda m: "Prova"),
    (re.compile(r"\b(?:entrega|prazo)\b.{0,40}\b(trabalho|projeto|relatorio|lista)\b"), lambda m: f"Entrega de {m.group(1).replace('relatorio', 'relatório')}"),
    (re.compile(r"\bseminario"), lambda m: "Seminário"),
    (re.compile(r"\bapresentacao\b.{0,30}\b(?:projeto|trabalho)\b"), lambda m: "Apresentação de projeto"),
]


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto.casefold()) if not unicodedata.combining(c))


def _datas_na_linha(linha: str, ano: int) -> list[date]:
    achadas = []
    for d, m, a in _DATA_NUM_RE.findall(linha):
        achadas.append((int(d), int(m), int(a) if a else ano))
    for d, mes, a in _DATA_EXT_RE.findall(linha):
        achadas.append((int(d), MESES[mes], int(a) if a else ano))
    datas = []
    for d, m, a in achadas:
        if a < 100:
            a += 2000
        try:
            datas.append(date(a, m, d))
        except ValueError:
            continue
    return datas


def extrair_datas(texto: str, ano: int) -> list[dict[str, str]]:
    """Linhas com data e tipo de avaliação -> [{data, rotulo}], sem repetição, em ordem."""
    eventos: dict[tuple[str, str], dict[str, str]] = {}
    for bruta in texto.splitlines():
        if privacidade.contem_pii_proibido(bruta):
            continue
        linha = _sem_acento(bruta)
        tipo = next((rotulo(m) for padrao, rotulo in _TIPOS if (m := padrao.search(linha))), None)
        if not tipo:
            continue
        for d in _datas_na_linha(linha, ano):
            eventos.setdefault((d.isoformat(), tipo), {"data": d.isoformat(), "rotulo": tipo})
    return sorted(eventos.values(), key=lambda e: (e["data"], e["rotulo"]))


def processar_plano_em_memoria(conteudo: bytes, ano: int | None = None) -> dict[str, Any]:
    privacidade.validar_pdf_em_memoria(conteudo)
    texto = privacidade._normalizar_small_caps(privacidade.extrair_texto_pdf_em_memoria(conteudo))
    ano = ano or date.today().year
    codigo = next(iter(privacidade._CODIGO_NO_TEXTO_RE.findall(texto)), None)
    datas = extrair_datas(texto, ano)
    return {
        "sucesso": bool(datas),
        "codigo_disciplina": codigo,
        "datas": datas,
        "mensagem": ("Confira cada data com o plano antes de usar: a leitura é automática."
                     if datas else "Não encontrei datas de prova ou entrega neste PDF."),
        "campos_mantidos": ["codigo_disciplina", "data", "rotulo"],
        "persistido_em_servidor": False,
        "enviado_llm_externo": False,
    }
