"""Consulta determinística à oferta pública de turmas da FCTE (SIGAA · Issue #56).

Encapsula a leitura validada de ``rag/dados/turmas/fcte_<semestre>.json`` na classe
``OfertaTurmas``, reutilizada tanto pela ferramenta pública ``oferta_turmas`` quanto
pela hidratação do perfil do estudante em ``minha_agenda``.
"""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata
from typing import Any

import jsonschema

from . import config
from .grafo_curricular import CODIGO, carregar_repositorio_grafos

_SCHEMA_TURMAS = Path(__file__).resolve().parent / "coleta" / "schema_turmas.json"

_DIAS_MAP = {
    "seg": "segunda",
    "segunda": "segunda",
    "segunda-feira": "segunda",
    "ter": "terça",
    "terca": "terça",
    "terca-feira": "terça",
    "qua": "quarta",
    "quarta": "quarta",
    "quarta-feira": "quarta",
    "qui": "quinta",
    "quinta": "quinta",
    "quinta-feira": "quinta",
    "sex": "sexta",
    "sexta": "sexta",
    "sexta-feira": "sexta",
    "sab": "sábado",
    "sabado": "sábado",
    "dom": "domingo",
    "domingo": "domingo",
}

_STOPWORDS_CONSULTA = re.compile(
    r"\b(?:que\s+horas\s+(?:e|eh|tem|sera|comeca|acontece)\s*(?:a\s+|as\s+)?(?:aulas?\s+)?(?:de|da|do|das|dos)?|"
    r"quais?\s+(?:sao\s+)?(?:os\s+|o\s+|as\s+|a\s+)?(?:horarios?|salas?|turmas?|dias?)\s*(?:de|da|do|das|dos)?|"
    r"qual\s+(?:e\s+|eh\s+)?(?:a\s+|o\s+)?(?:horario|sala|local|turma)\s*(?:de|da|do|das|dos)?|"
    r"onde\s+(?:e|eh|fica|acontece|sera)\s*(?:a\s+|as\s+)?(?:aulas?\s+)?(?:de|da|do|das|dos)?|"
    r"em\s+(?:qual|que)\s+sala\s*(?:e|eh|fica|tem)?\s*(?:a\s+)?(?:aula\s+)?(?:de|da|do|das|dos)?|"
    r"horarios?\s+(?:de|da|do|das|dos)|"
    r"aulas?\s+(?:de|da|do|das|dos)|"
    r"turmas?\s+(?:ofertadas?\s+)?(?:de|da|do|das|dos)?|"
    r"oferta\s+(?:de|da|do|das|dos)|"
    r"turma\s+\d{1,2}|t\d{1,2}|"
    r"na\s+(?:segunda|terca|quarta|quinta|sexta|sabado|domingo)(?:-feira)?|"
    r"no\s+(?:sabado|domingo)|"
    r"(?:segunda|terca|quarta|quinta|sexta|sabado|domingo)(?:-feira)?|"
    r"hoje|amanha|na\s+fcte|no\s+gama|da\s+fcte|em\s+20\d{2}(?:\.[12]|/[12])?)\b",
    re.I,
)


def _norm(texto: str) -> str:
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    )
    return re.sub(r"\s+", " ", sem_acento).strip().lower()


def _normalizar_turma(turma: str | int | None) -> str | None:
    if turma is None:
        return None
    bruto = str(turma).strip().upper()
    bruto = re.sub(r"^(?:TURMA\s*|T)", "", bruto).strip()
    if not bruto:
        return None
    if bruto.isdigit():
        return bruto.zfill(2)
    return bruto


def normalizar_dia_turma(dia: str | None) -> str | None:
    if not dia:
        return None
    chave = _norm(dia)
    return _DIAS_MAP.get(chave)


@dataclass(frozen=True)
class TurmaOferta:
    """Representação imutável de uma turma ofertada na FCTE (SIGAA público)."""

    codigo: str
    nome: str
    turma: str
    ano_periodo: str
    horario_sigaa: str | None
    aulas: tuple[dict[str, str], ...]
    local: str | None
    salas: tuple[str, ...]
    id_componente: str | None = None
    periodo_letivo: dict[str, str] | None = None

    def para_dict(self) -> dict[str, Any]:
        return {
            "codigo": self.codigo,
            "nome": self.nome,
            "turma": self.turma,
            "ano_periodo": self.ano_periodo,
            "horario_sigaa": self.horario_sigaa,
            "aulas": [dict(a) for a in self.aulas],
            "local": self.local,
            "salas": list(self.salas),
        }

    def formatar_horarios(self, dia: str | None = None) -> str:
        dia_norm = normalizar_dia_turma(dia)
        aulas_filtradas = [
            a for a in self.aulas if dia_norm is None or a["dia"] == dia_norm
        ]
        if not aulas_filtradas:
            return "horário não informado"
        return ", ".join(f"{a['dia']} {a['inicio']}–{a['fim']}" for a in aulas_filtradas)

    def formatar_linha(self, dia: str | None = None) -> str:
        horarios = self.formatar_horarios(dia=dia)
        sigaa = f" ({self.horario_sigaa})" if self.horario_sigaa else ""
        local_txt = self.local or (", ".join(self.salas) if self.salas else "local não informado")
        return (
            f"{self.nome} ({self.codigo}) · Turma {self.turma} — "
            f"{horarios}{sigaa} · Local: {local_txt}"
        )


class OfertaTurmas:
    """Catálogo estruturado de turmas ofertadas na FCTE em um período letivo."""

    def __init__(self, dados: dict[str, Any]):
        self.dados = dados
        self.ano_periodo: str = str(dados["ano_periodo"])
        self.fonte_raw: dict[str, Any] = dict(dados["fonte"])
        self.turmas: tuple[TurmaOferta, ...] = tuple(
            TurmaOferta(
                codigo=str(t["codigo"]).upper(),
                nome=str(t["nome"]),
                turma=_normalizar_turma(t["turma"]) or str(t["turma"]),
                ano_periodo=str(t["ano_periodo"]),
                horario_sigaa=t.get("horario_sigaa"),
                aulas=tuple(dict(a) for a in (t.get("aulas") or ())),
                local=t.get("local"),
                salas=tuple(str(s) for s in (t.get("salas") or ())),
                id_componente=t.get("id_componente"),
                periodo_letivo=dict(t["periodo_letivo"]) if t.get("periodo_letivo") else None,
            )
            for t in dados["turmas"]
        )
        self._por_codigo: dict[str, list[TurmaOferta]] = {}
        self._nomes_por_codigo: dict[str, str] = {}
        for t in self.turmas:
            self._por_codigo.setdefault(t.codigo, []).append(t)
            self._nomes_por_codigo.setdefault(t.codigo, t.nome)
        for lista in self._por_codigo.values():
            lista.sort(key=lambda t: t.turma)

    @classmethod
    def carregar(cls, caminho: Path | None = None) -> "OfertaTurmas":
        alvo = caminho or cls._descobrir_json_padrao()
        if not alvo or not alvo.exists():
            raise FileNotFoundError(
                f"Arquivo de oferta de turmas não encontrado: {alvo or config.TURMAS_DIR}"
            )
        dados = json.loads(alvo.read_text(encoding="utf-8"))
        if _SCHEMA_TURMAS.exists():
            schema = json.loads(_SCHEMA_TURMAS.read_text(encoding="utf-8"))
            jsonschema.validate(dados, schema)
        return cls(dados)

    @staticmethod
    def _descobrir_json_padrao() -> Path | None:
        if config.TURMAS_JSON.exists():
            return config.TURMAS_JSON
        if config.TURMAS_DIR.exists():
            candidatos = sorted(config.TURMAS_DIR.glob("fcte_*.json"), reverse=True)
            if candidatos:
                return candidatos[0]
        return config.TURMAS_JSON

    def fonte_dict(self) -> dict[str, Any]:
        return {
            "doc_id": "F59",
            "titulo": f"Oferta de turmas da FCTE {self.ano_periodo} (SIGAA público)",
            "orgao": self.fonte_raw.get("orgao", "UnB · SIGAA (consulta pública)"),
            "pagina": 1,
            "secao": f"Oferta de turmas · {self.ano_periodo}",
            "url": self.fonte_raw.get("url", "https://sigaa.unb.br/sigaa/public/turmas/listar.jsf"),
            "chunk_id": f"F59-turmas-{self.ano_periodo}",
        }

    def _resolver_equivalentes(self, codigo: str) -> list[str]:
        cod = codigo.upper()
        if cod in self._por_codigo:
            return [cod]
        try:
            repo = carregar_repositorio_grafos()
        except Exception:
            return []
        encontrados: list[str] = []
        for grafo in repo.curriculos.values():
            for eq in grafo.equivalentes_de(cod):
                if eq.codigo in self._por_codigo and eq.codigo not in encontrados:
                    encontrados.append(eq.codigo)
        return encontrados

    def por_codigo(
        self,
        codigo: str,
        turma: str | None = None,
        dia: str | None = None,
    ) -> list[TurmaOferta]:
        codigos = self._resolver_equivalentes(codigo)
        turma_norm = _normalizar_turma(turma)
        dia_norm = normalizar_dia_turma(dia)
        saida: list[TurmaOferta] = []
        for cod in codigos:
            for item in self._por_codigo.get(cod, []):
                if turma_norm and item.turma != turma_norm:
                    continue
                if dia_norm and not any(a["dia"] == dia_norm for a in item.aulas):
                    continue
                saida.append(item)
        return saida

    def _buscar_codigos_por_texto(self, consulta: str) -> tuple[list[str], bool]:
        """Resolve códigos de disciplinas mencionados na consulta.

        Retorna ``(codigos_na_oferta, disciplina_identificada)`` para distinguir
        'disciplina não ofertada em 2026.2' de 'consulta sem disciplina'.
        """
        codigos_mencionados = [c.upper() for c in CODIGO.findall(consulta)]
        if codigos_mencionados:
            resolvidos: list[str] = []
            for cod in codigos_mencionados:
                for alvo in self._resolver_equivalentes(cod):
                    if alvo not in resolvidos:
                        resolvidos.append(alvo)
            return resolvidos, True

        consulta_norm = _norm(consulta)
        # 1. Nome exato de disciplina presente na oferta (mais longos primeiro)
        pares_ordenados = sorted(
            self._nomes_por_codigo.items(),
            key=lambda kv: len(_norm(kv[1])),
            reverse=True,
        )
        encontrados: list[str] = []
        restante = consulta_norm
        for cod, nome in pares_ordenados:
            nome_norm = _norm(nome)
            if len(nome_norm) >= 4 and re.search(
                rf"(?<![a-z0-9]){re.escape(nome_norm)}(?![a-z0-9])", restante
            ):
                encontrados.append(cod)
                restante = re.sub(
                    rf"(?<![a-z0-9]){re.escape(nome_norm)}(?![a-z0-9])", " ", restante
                )
        if encontrados:
            return encontrados, True

        # 2. Siglas e apelidos via grafo curricular (ex.: MDS, APC, OO, SBD1, Cálculo 1)
        try:
            repo = carregar_repositorio_grafos()
            cods_grafo: list[str] = []
            for grafo in repo.curriculos.values():
                for disc in grafo.buscar_disciplinas(consulta):
                    if disc.codigo not in cods_grafo:
                        cods_grafo.append(disc.codigo)
            if cods_grafo:
                na_oferta: list[str] = []
                for cod in cods_grafo:
                    for alvo in self._resolver_equivalentes(cod):
                        if alvo not in na_oferta:
                            na_oferta.append(alvo)
                return na_oferta, True
        except Exception:
            pass

        # 3. Termo limpo (remove boilerplate da pergunta) -> substring ou similaridade alta (typos leves)
        termo = _STOPWORDS_CONSULTA.sub(" ", consulta_norm)
        termo = re.sub(r"[?!.,;:()\[\]]+", " ", termo)
        termo = re.sub(r"\s+", " ", termo).strip()
        if len(termo) < 4:
            return [], False

        substrings = [
            cod for cod, nome in pares_ordenados
            if re.search(rf"(?<![a-z0-9]){re.escape(termo)}(?![a-z0-9])", _norm(nome))
        ]
        if substrings:
            return substrings, True

        # Fuzzy leve para erros de digitação comuns (ex.: "Teste de Software" -> "Testes de Software")
        melhor_ratio = 0.0
        melhor_cods: list[str] = []
        for cod, nome in pares_ordenados:
            ratio = SequenceMatcher(None, termo, _norm(nome)).ratio()
            if ratio > melhor_ratio:
                melhor_ratio = ratio
                melhor_cods = [cod]
            elif ratio == melhor_ratio and ratio >= 0.84:
                melhor_cods.append(cod)
        if melhor_ratio >= 0.84:
            return melhor_cods, True

        return [], False

    def buscar(
        self,
        consulta: str,
        codigo: str | None = None,
        turma: str | None = None,
        dia: str | None = None,
    ) -> tuple[list[TurmaOferta], dict[str, Any]]:
        """Busca turmas por código explícito ou consulta textual, com filtros opcionais."""
        turma_norm = _normalizar_turma(turma)
        dia_norm = normalizar_dia_turma(dia)

        if codigo:
            itens = self.por_codigo(codigo, turma=turma_norm, dia=dia_norm)
            return itens, {
                "disciplina_identificada": True,
                "codigos_resolvidos": sorted({t.codigo for t in itens}),
                "turma_filtro": turma_norm,
                "dia_filtro": dia_norm,
            }

        codigos, identificada = self._buscar_codigos_por_texto(consulta)
        itens: list[TurmaOferta] = []
        for cod in codigos:
            itens.extend(self.por_codigo(cod, turma=turma_norm, dia=dia_norm))
        itens.sort(key=lambda t: (t.codigo, t.turma))
        return itens, {
            "disciplina_identificada": identificada,
            "codigos_resolvidos": codigos,
            "turma_filtro": turma_norm,
            "dia_filtro": dia_norm,
        }

    def hidratar_perfil(
        self,
        perfil: dict[str, Any],
        dia: str | None = None,
    ) -> tuple[list[dict[str, Any]], list[str], bool]:
        """Combina ``perfil['aulas']`` manuais com ``perfil['turmas']``/``perfil['disciplinas']`` hidratados do SIGAA.

        Retorna ``(aulas_do_dia, avisos, usou_sigaa)``.
        """
        dia_norm = normalizar_dia_turma(dia)
        aulas_saida: list[dict[str, Any]] = []
        avisos: list[str] = []
        usou_sigaa = False

        # 1. Mantém retrocompatibilidade com perfil["aulas"] preenchido manualmente
        aulas_manuais = perfil.get("aulas")
        if isinstance(aulas_manuais, list):
            for a in aulas_manuais:
                if not isinstance(a, dict):
                    continue
                dia_item = normalizar_dia_turma(str(a.get("dia") or ""))
                if dia_norm and dia_item != dia_norm:
                    continue
                aulas_saida.append({
                    "dia": str(a.get("dia") or dia_norm or ""),
                    "horario": str(a.get("horario") or "").strip(),
                    "codigo": str(a.get("codigo") or "").strip().upper(),
                    "turma": _normalizar_turma(a.get("turma")) or "",
                    "disciplina": str(a.get("disciplina") or a.get("nome") or "").strip(),
                    "sala": str(a.get("sala") or "").strip(),
                    "origem": "PERFIL",
                })

        # 2. Hidrata perfil["turmas"] e perfil["disciplinas"] usando a oferta oficial do SIGAA
        entradas_sigaa: list[Any] = []
        for chave in ("turmas", "disciplinas"):
            valor = perfil.get(chave)
            if isinstance(valor, list):
                entradas_sigaa.extend(valor)

        for entrada in entradas_sigaa:
            cod_req: str | None = None
            turma_req: str | None = None
            texto_req = ""
            if isinstance(entrada, dict):
                cod_req = str(entrada.get("codigo") or "").strip().upper() or None
                turma_req = _normalizar_turma(entrada.get("turma"))
                texto_req = str(entrada.get("disciplina") or entrada.get("nome") or cod_req or "").strip()
            elif isinstance(entrada, str):
                bruto = entrada.strip()
                m_cod_t = re.match(r"^([A-Z]{3,4}\d{4})(?:[\s\-/]+(?:T|TURMA\s*)?(\d{1,2}))?$", bruto, re.I)
                if m_cod_t:
                    cod_req = m_cod_t.group(1).upper()
                    turma_req = _normalizar_turma(m_cod_t.group(2))
                else:
                    texto_req = bruto

            if not cod_req and not texto_req:
                continue

            # Busca sem filtrar dia primeiro para saber se a disciplina existe na oferta
            turmas_encontradas, _ = self.buscar(texto_req or cod_req or "", codigo=cod_req, turma=turma_req)
            if not turmas_encontradas:
                rotulo = f"{cod_req or texto_req}" + (f" (Turma {turma_req})" if turma_req else "")
                avisos.append(f"Não encontrei {rotulo} na oferta {self.ano_periodo} da FCTE (SIGAA).")
                continue

            usou_sigaa = True
            for t in turmas_encontradas:
                local_txt = t.local or (", ".join(t.salas) if t.salas else "não informada")
                for aula in t.aulas:
                    if dia_norm and aula["dia"] != dia_norm:
                        continue
                    aulas_saida.append({
                        "dia": aula["dia"],
                        "horario": f"{aula['inicio']}–{aula['fim']}",
                        "codigo": t.codigo,
                        "turma": t.turma,
                        "disciplina": t.nome,
                        "sala": local_txt,
                        "horario_sigaa": t.horario_sigaa or "",
                        "origem": "SIGAA",
                    })

        aulas_saida.sort(key=lambda a: (a["horario"], a["codigo"], a.get("turma", "")))
        return aulas_saida, avisos, usou_sigaa


@lru_cache(maxsize=2)
def carregar_oferta_turmas(caminho: str | None = None) -> OfertaTurmas:
    """Carrega e valida uma única vez por processo a oferta de turmas da FCTE."""
    return OfertaTurmas.carregar(Path(caminho) if caminho else None)
