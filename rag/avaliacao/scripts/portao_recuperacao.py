"""Portão de recuperação do CI: reprova o PR se o BM25 piorar nas perguntas-ouro.

Lê o resultado que `python -m rumo_rag avaliar --modo bm25` grava em
avaliacao/resultados/resultado_recuperacao.json e compara com avaliacao/limiares_ci.json.
Sai com código 1 abaixo de qualquer mínimo. Escreve o resumo no GITHUB_STEP_SUMMARY.

Uso (em rag/): python -m rumo_rag avaliar --modo bm25 && python avaliacao/scripts/portao_recuperacao.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

RAG = Path(__file__).resolve().parents[2]


def main() -> int:
    limiares = json.loads((RAG / "avaliacao" / "limiares_ci.json").read_text(encoding="utf-8"))
    resultados = json.loads((RAG / "avaliacao" / "resultados" / "resultado_recuperacao.json").read_text(encoding="utf-8"))
    atual = next((r for r in resultados if r.get("modo") == limiares["modo"]), None)
    if atual is None:
        print(f"Resultado do modo {limiares['modo']} não encontrado: rode `python -m rumo_rag avaliar --modo {limiares['modo']}`.")
        return 1
    problemas = [f"{m} = {atual.get(m, 0):.3f} abaixo do mínimo {v:.3f}"
                 for m, v in limiares["minimos"].items() if atual.get(m, 0) + 1e-9 < v]
    falhas = [d["id"] for d in atual.get("detalhes", []) if d.get("pos") is None]
    linhas = [f"### Portão de recuperação ({limiares['modo']}, {atual['n']} perguntas-ouro)", "",
              "| métrica | atual | mínimo | linha de base |", "|---|---|---|---|"]
    linhas += [f"| {m} | {atual.get(m, 0):.3f} | {v:.3f} | {limiares['linha_base'].get(m, 0):.3f} |" for m, v in limiares["minimos"].items()]
    if falhas:
        linhas.append(f"\nSem documento esperado no top-k: {', '.join(falhas)}")
    linhas.append("\n**Reprovado:** " + "; ".join(problemas) if problemas else "\n**Aprovado.**")
    resumo = "\n".join(linhas) + "\n"
    print(resumo)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(resumo)
    return 1 if problemas else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
