#!/usr/bin/env python3
"""Smoke test ponta a ponta contra a API do RUmo publicada (VM Azure / HTTPS).

Separado da suíte offline (`rag/testes/`) para não depender de rede nem de cota de LLM no CI.

Uso:
    python scripts/smoke_test_producao.py
    python scripts/smoke_test_producao.py https://rumo-api-fcte.chilecentral.cloudapp.azure.com
"""
from __future__ import annotations

import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.request

try:
    import certifi

    _SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    _SSL_CTX = ssl.create_default_context()

BASE_PADRAO = "https://rumo-api-fcte.chilecentral.cloudapp.azure.com"


def _req(
    base: str,
    method: str,
    path: str,
    *,
    body: dict | None = None,
    raw_bytes: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 45,
) -> tuple[int, int, dict[str, str], object]:
    url = base.rstrip("/") + path
    hdrs = {"Accept": "application/json", **(headers or {})}
    if raw_bytes is not None:
        data = raw_bytes
    elif body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    else:
        data = None

    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX) as resp:
            ms = int((time.monotonic() - t0) * 1000)
            txt = resp.read().decode("utf-8", errors="replace")
            try:
                payload = json.loads(txt)
            except json.JSONDecodeError:
                payload = txt
            return resp.status, ms, dict(resp.headers.items()), payload
    except urllib.error.HTTPError as exc:
        ms = int((time.monotonic() - t0) * 1000)
        txt = exc.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(txt)
        except json.JSONDecodeError:
            payload = txt
        return exc.code, ms, dict(exc.headers.items()), payload


def main() -> int:
    base = sys.argv[1] if len(sys.argv) > 1 else BASE_PADRAO
    token = os.getenv("RUMO_API_TOKEN", "").strip()
    auth = {"Authorization": f"Bearer {token}"} if token else {}
    falhas: list[str] = []

    def verificar(nome: str, cond: bool, detalhe: str = "") -> None:
        marca = "OK" if cond else "FALHOU"
        print(f"[{marca:6s}] {nome}" + (f" — {detalhe}" if detalhe else ""))
        if not cond:
            falhas.append(f"{nome}: {detalhe}")

    print(f"Smoke test de produção em: {base}\n")

    # 1. /saude + busca híbrida + d1-omni + headers OWASP
    st, ms, hdrs, d = _req(base, "GET", "/saude")
    h_lc = {k.lower(): v for k, v in hdrs.items()}
    verificar("GET /saude HTTP 200", st == 200, f"status={st} ({ms}ms)")
    if isinstance(d, dict):
        verificar("Busca híbrida ativa", d.get("busca") == "hibrido" and d.get("busca_hibrida_disponivel") is True, str(d.get("busca")))
        clf = d.get("classificador") or {}
        verificar("Classificador d1-omni carregado", clf.get("ativo") is True and clf.get("carregado") is True, str(clf))
        verificar("Chunks >= 2000", int(d.get("chunks") or 0) >= 2000, f"chunks={d.get('chunks')}")
        verificar("Cardápio semanal presente", d.get("cardapio_semanal") is True)
    verificar("Header X-Request-Id", bool(h_lc.get("x-request-id")), str(h_lc.get("x-request-id")))
    verificar("Header X-Content-Type-Options=nosniff", h_lc.get("x-content-type-options") == "nosniff", str(h_lc.get("x-content-type-options")))

    # 2. Rotas estruturadas principais
    if token:
        st_sem, _, _, _ = _req(base, "GET", "/grafo")
        verificar("GET /grafo sem token -> 401", st_sem == 401, f"status={st_sem}")
    for rota in ("/cardapio", "/precos", "/calendario", "/grafo", "/turmas?limite=3", "/privacidade/documento"):
        st, ms, hdrs, _ = _req(base, "GET", rota, headers=auth)
        verificar(f"GET {rota}", st == 200, f"status={st} ({ms}ms)")
        if rota == "/privacidade/documento":
            hl = {k.lower(): v for k, v in hdrs.items()}
            verificar("Cache-Control: no-store em /privacidade/documento", hl.get("cache-control") == "no-store", str(hl.get("cache-control")))

    # 3. Milton Proativo
    st, ms, _, d = _req(base, "POST", "/proativo", body={"hora": "11:45", "no_campus": True}, headers=auth)
    verificar("POST /proativo", st == 200 and isinstance(d, dict), f"status={st} ({ms}ms)")

    # 4. Pergunta composta RU (Grupo I + almoço) com LLM real + trace
    st, ms, _, d = _req(
        base,
        "POST",
        "/perguntar?trace=true",
        body={"pergunta": "Qual o preço do almoço no RU para estudante do grupo I e o que tem no almoço de hoje?"},
        headers=auth,
    )
    ok_q1 = st == 200 and isinstance(d, dict) and d.get("backend") == "openai" and d.get("valores_sem_fonte") == []
    verificar(
        "POST /perguntar (composta RU · LLM real)",
        ok_q1,
        f"status={st} backend={d.get('backend') if isinstance(d, dict) else '?'} ({ms}ms)",
    )

    # 5. Pergunta Fluxo (FGA0314)
    st, ms, _, d = _req(base, "POST", "/perguntar", body={"pergunta": "Quais os pré-requisitos de FGA0314?"}, headers=auth)
    ok_q2 = st == 200 and isinstance(d, dict) and d.get("valores_sem_fonte") == [] and "FGA0312" in (d.get("resposta") or "")
    verificar("POST /perguntar (Fluxo FGA0314)", ok_q2, f"status={st} ({ms}ms)")

    # 6. Hardening / casos negativos
    st, _, _, _ = _req(base, "POST", "/perguntar", body={"pergunta": "    "}, headers=auth)
    verificar("POST /perguntar só espaços -> 422", st == 422, f"status={st}")

    st, _, _, _ = _req(base, "GET", "/grafo?curso=medicina", headers=auth)
    verificar("GET /grafo?curso=medicina -> 404", st == 404, f"status={st}")

    st, _, _, d = _req(
        base,
        "POST",
        "/privacidade/extrair",
        raw_bytes=b"%PDF-1.4 lixo corrompido",
        headers={"Content-Type": "application/pdf", **auth},
    )
    ok_pdf = st == 200 and isinstance(d, dict) and d.get("recusado") is True and d.get("motivo") == "pdf_invalido"
    verificar("POST /privacidade/extrair PDF corrompido -> recusa sem 500", ok_pdf, f"status={st}")

    st, _, _, _ = _req(base, "POST", "/cardapio/atualizar")
    verificar("POST /cardapio/atualizar sem token -> 401/403", st in (401, 403), f"status={st}")

    print(f"\nResumo: {len(falhas)} falha(s).")
    return 1 if falhas else 0


if __name__ == "__main__":
    raise SystemExit(main())
