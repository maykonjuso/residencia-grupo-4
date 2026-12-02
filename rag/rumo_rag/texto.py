"""Utilitários compartilhados de normalização textual e dias da semana (stdlib)."""

from __future__ import annotations

import re
import unicodedata

DIAS_SEMANA: tuple[str, ...] = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
)


def sem_acentos(texto: str) -> str:
    """Remove diacríticos Unicode e converte para minúsculas via `casefold()`."""
    decomposto = unicodedata.normalize("NFKD", texto or "")
    return "".join(ch for ch in decomposto if not unicodedata.combining(ch)).casefold()


def normalizar_texto(texto: str) -> str:
    """Remove acentos, reduz para minúsculas e colapsa espaços consecutivos."""
    return re.sub(r"\s+", " ", sem_acentos(texto)).strip()


def slugify(texto: str, padrao: str = "item") -> str:
    """Converte texto arbitrário em identificador ASCII minúsculo separado por hífens."""
    return re.sub(r"[^a-z0-9]+", "-", sem_acentos(texto)).strip("-") or padrao
