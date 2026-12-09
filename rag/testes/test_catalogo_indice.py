"""Catálogo × índice: todo documento cadastrado está no RAG, ou está fora de propósito.

Divergência entre `rag/catalogo.yaml`, `rag/dados/chunks.jsonl` e os números do `CLAUDE.md`
já aconteceu: a F60 (#82) entrou no catálogo sem reindexação, e quem rodava a ingestão
localmente via 2.004 chunks em vez de 2.001. Estes testes fazem o CI acusar isso na hora.

    pytest rag/testes/test_catalogo_indice.py -v
"""
import json
import re
from pathlib import Path

import yaml

RAG = Path(__file__).resolve().parents[1]
RAIZ = RAG.parent

# Documentos do catálogo que NÃO entram no índice de busca, com o motivo.
# Ao reindexar um deles (ou tirar outro do índice), atualize esta lista e o CLAUDE.md.
FORA_DO_INDICE = {
    "F56": "cardápio da semana, lido em JSON (cardapio_semanal.json) pelo Agente do RU",
    "F60": "estruturas curriculares do SIGAA (#82): usada pelo grafo curricular; reindexação no RAG pendente",
}


def _catalogo() -> set[str]:
    with open(RAG / "catalogo.yaml", encoding="utf-8") as f:
        return {d["id"] for d in yaml.safe_load(f)["documentos"]}


def _chunks() -> list[dict]:
    with open(RAG / "dados" / "chunks.jsonl", encoding="utf-8") as f:
        return [json.loads(linha) for linha in f if linha.strip()]


def test_todo_documento_do_catalogo_esta_no_indice_ou_na_lista_de_excecoes():
    catalogo = _catalogo()
    indexados = {c["doc_id"] for c in _chunks()}
    fora = catalogo - indexados
    nao_explicados = sorted(fora - set(FORA_DO_INDICE))
    assert not nao_explicados, (
        f"Documentos do catálogo sem chunks no índice: {nao_explicados}. "
        "Rode a ingestão (python -m rumo_rag ingerir) ou registre o motivo em FORA_DO_INDICE."
    )


def test_lista_de_excecoes_nao_esta_desatualizada():
    catalogo = _catalogo()
    indexados = {c["doc_id"] for c in _chunks()}
    for doc_id, motivo in FORA_DO_INDICE.items():
        assert doc_id in catalogo, f"{doc_id} está em FORA_DO_INDICE mas não existe no catálogo"
        assert doc_id not in indexados, (
            f"{doc_id} já está indexado: tire-o de FORA_DO_INDICE e atualize o CLAUDE.md ({motivo})"
        )


def test_indice_nao_tem_documento_fora_do_catalogo():
    catalogo = _catalogo()
    orfaos = sorted({c["doc_id"] for c in _chunks()} - catalogo)
    assert not orfaos, f"chunks.jsonl tem documentos que não estão no catálogo: {orfaos}"


def _numero(texto: str) -> int:
    return int(texto.replace(".", ""))


def test_numeros_do_claude_md_batem_com_os_arquivos():
    """A tabela 'Números e suas fontes de verdade' do CLAUDE.md é a referência das páginas."""
    claude = (RAIZ / "CLAUDE.md").read_text(encoding="utf-8")
    m_fontes = re.search(r"\|\s*([\d.]+) fontes \(", claude)
    m_chunks = re.search(r"\|\s*([\d.]+) chunks \(([\d.]+) fontes", claude)
    assert m_fontes and m_chunks, "tabela de fontes de verdade não encontrada no CLAUDE.md"

    catalogo = _catalogo()
    chunks = _chunks()
    assert _numero(m_fontes.group(1)) == len(catalogo), (
        f"CLAUDE.md diz {m_fontes.group(1)} fontes; o catálogo tem {len(catalogo)}"
    )
    assert _numero(m_chunks.group(1)) == len(chunks), (
        f"CLAUDE.md diz {m_chunks.group(1)} chunks; o chunks.jsonl tem {len(chunks)}"
    )
    assert _numero(m_chunks.group(2)) == len({c["doc_id"] for c in chunks}), (
        f"CLAUDE.md diz {m_chunks.group(2)} fontes indexadas; o chunks.jsonl tem "
        f"{len({c['doc_id'] for c in chunks})}"
    )
