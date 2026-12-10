"""Etapas 4 e 5 da ingestão (embeddings + banco vetorial) e a busca híbrida."""
from functools import lru_cache
import heapq
import json
import re

from . import config
from .reescrita import decompor

STOPWORDS = set("""a o as os de da do das dos e é em no na nos nas um uma para por com que se ao à
às como mais ou qual quais quando onde ser sua seu meu minha eu tem há""".split())

# Normalização léxica leve para o BM25 (cobre descasamentos comuns sem depender de embeddings).
SINONIMOS_BM25 = {
    "preço": "valor",
    "preços": "valor",
    "preco": "valor",
    "precos": "valor",
    "custa": "valor",
    "custam": "valor",
    "custo": "valor",
    "custos": "valor",
    "valores": "valor",
    "tarifa": "valor",
    "tarifas": "valor",
    "paga": "valor",
    "pagam": "valor",
    "pagar": "valor",
    "refeições": "refeição",
    "refeicoes": "refeição",
    "refeicao": "refeição",
    "estudantes": "estudante",
}


TOKEN = re.compile(r"\d{1,2}/\d{1,2}(?:/\d{2,4})?|[a-z]{2,4}\d{3,4}|[a-z0-9à-ú]+")


def tokenizar(t: str) -> list[str]:
    """Datas (11/11/2026) e códigos de disciplina (FGA0314) viram um termo só:
    são exatamente o que a busca vetorial tem dificuldade de distinguir."""
    toks = []
    for w in TOKEN.findall(t.lower()):
        if w in STOPWORDS:
            continue
        w = SINONIMOS_BM25.get(w, w)
        if "/" in w:                       # normaliza 11/11/2026 e 11/11 para o mesmo termo extra
            partes = w.split("/")
            toks.append(f"{int(partes[0]):02d}/{int(partes[1]):02d}")
        toks.append(w)
    return toks


@lru_cache(maxsize=1)
def modelo_embedding():
    from sentence_transformers import SentenceTransformer
    from .reescrita import dispositivo_gpu
    # fp16 na GPU (CUDA ou MPS): metade da memória (bge-m3 ~1,1 GB), sobra espaço para o LLM na mesma placa
    dev, dtype = dispositivo_gpu()
    kw = {"device": dev, "model_kwargs": {"dtype": dtype}} if dev != "cpu" else {}
    return SentenceTransformer(config.MODELO_EMBEDDING, **kw)


def embed_passagens(textos: list[str]):
    pre = "passage: " if config.PREFIXOS_E5 else ""
    return modelo_embedding().encode([pre + t for t in textos], batch_size=16,
                                     normalize_embeddings=True, show_progress_bar=True)


def embed_consulta(q: str):
    pre = "query: " if config.PREFIXOS_E5 else ""
    return modelo_embedding().encode([pre + q], normalize_embeddings=True)[0]


def colecao(recriar: bool = False):
    import chromadb  # só a busca densa precisa; o modo bm25 roda sem chromadb/torch
    from chromadb.config import Settings

    cliente = chromadb.PersistentClient(
        path=str(config.CHROMA),
        settings=Settings(anonymized_telemetry=False),
    )
    if recriar:
        try:
            cliente.delete_collection(config.COLECAO)
        except Exception:
            pass
    return cliente.get_or_create_collection(config.COLECAO, metadata={"hnsw:space": "cosine"})


def salvar_chunks(chunks: list[dict]) -> None:
    """Grava os chunks em JSONL de forma atômica (sem cardápios e sem tocar no ChromaDB)."""
    chunks = [c for c in chunks if c.get("tipo") != "cardapio"]
    config.CHUNKS.parent.mkdir(parents=True, exist_ok=True)
    tmp = config.CHUNKS.with_suffix(".jsonl.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    tmp.replace(config.CHUNKS)


def indexar(chunks: list[dict]) -> None:
    import importlib.util
    import sys

    faltando = [
        pkg for pkg in ("sentence_transformers", "chromadb")
        if sys.modules.get(pkg) is None and importlib.util.find_spec(pkg) is None
    ]
    if faltando:
        raise ImportError(
            f"Dependências ausentes para indexação vetorial ({', '.join(faltando)}). "
            "Use `ingerir --somente-chunks` ou instale requirements.txt."
        )
    # Cardápios semanais não entram na RAG (são servidos via cardapio_semanal.json + ferramentas).
    chunks = [c for c in chunks if c.get("tipo") != "cardapio"]
    salvar_chunks(chunks)
    vetores = embed_passagens([c["texto_indexado"] for c in chunks])
    col = colecao(recriar=True)
    campos = (
        "doc_id", "titulo", "orgao", "eixo", "curso", "tipo",
        "url", "data", "coleta", "pagina", "secao",
    )
    for i in range(0, len(chunks), 500):
        lote = chunks[i:i + 500]
        col.add(ids=[c["chunk_id"] for c in lote],
                embeddings=[v.tolist() for v in vetores[i:i + 500]],
                documents=[c["texto"] for c in lote],
                metadatas=[{k: c[k] for k in campos} for c in lote])
    print(f"{col.count()} chunks indexados em {config.CHROMA}")


_POR_ID_CACHE: tuple[int, dict[str, dict]] | None = None


@lru_cache(maxsize=1)
def _bm25():
    from rank_bm25 import BM25Okapi

    with open(config.CHUNKS, encoding="utf-8") as f:
        chunks = [
            c for c in (json.loads(l) for l in f if l.strip())
            if c.get("tipo") != "cardapio"
        ]
    return chunks, BM25Okapi([tokenizar(c["texto_indexado"]) for c in chunks])


def _mapa_por_id(chunks: list[dict]) -> dict[str, dict]:
    """Cacheia `chunk_id -> chunk` ligado à identidade da lista retornada por `_bm25()`."""
    global _POR_ID_CACHE
    chave = id(chunks)
    if _POR_ID_CACHE is not None and _POR_ID_CACHE[0] == chave:
        return _POR_ID_CACHE[1]
    por_id = {c["chunk_id"]: c for c in chunks}
    _POR_ID_CACHE = (chave, por_id)
    return por_id


def _buscar_simples(pergunta: str, k: int = config.TOP_K, modo: str = "hibrido",
                    eixo: str | None = None) -> list[dict]:
    """Executa busca (denso | bm25 | hibrido) para uma única consulta sem decomposição."""
    chunks, bm25 = _bm25()
    por_id = _mapa_por_id(chunks)
    rankings: list[list[str]] = []
    distancias: dict[str, float] = {}
    pesos: list[float] = []

    # datas e códigos são identificadores exatos: o embedding quase não os distingue
    # (todos os dias do cardápio ficam com a mesma similaridade), o BM25 sim.
    tem_identificador = bool(re.search(r"\d{1,2}/\d{1,2}|\b[a-z]{2,4}\d{3,4}\b", pergunta.lower()))
    if modo in ("denso", "hibrido"):
        filtro = {"eixo": eixo} if eixo else None
        r = colecao().query(query_embeddings=[embed_consulta(pergunta).tolist()],
                            n_results=config.CANDIDATOS, where=filtro)
        rankings.append(r["ids"][0]); pesos.append(1.0)
        for cid, dist in zip(r["ids"][0], r["distances"][0]):
            distancias[cid] = min(dist, distancias.get(cid, 2.0))

    if modo in ("bm25", "hibrido"):
        notas = bm25.get_scores(tokenizar(pergunta))
        elegiveis = (
            range(len(chunks))
            if not eixo
            else (i for i, c in enumerate(chunks) if c["eixo"] == eixo)
        )
        top_indices = heapq.nlargest(config.CANDIDATOS, elegiveis, key=notas.__getitem__)
        rankings.append([chunks[i]["chunk_id"] for i in top_indices])
        pesos.append(config.PESO_BM25_IDENTIFICADOR if tem_identificador else 1.0)

    fusao: dict[str, float] = {}
    for ranking, peso in zip(rankings, pesos):
        for pos, cid in enumerate(ranking):
            fusao[cid] = fusao.get(cid, 0.0) + peso / (config.RRF_K + pos + 1)

    resultado = []
    for cid, nota in sorted(fusao.items(), key=lambda x: -x[1])[:k]:
        if cid not in por_id:
            continue
        c = dict(por_id[cid])
        c["nota_rrf"] = round(nota, 5)
        if cid in distancias:
            c["similaridade"] = round(1 - distancias[cid], 4)
        resultado.append(c)
    return resultado


def buscar_com_subperguntas(pergunta: str, subperguntas: list[str], k: int = config.TOP_K,
                            modo: str = "hibrido", eixo: str | None = None) -> list[dict]:
    """Busca cada subpergunta + consulta original e faz fusão intercalada (round-robin)."""
    if not subperguntas:
        return _buscar_simples(pergunta, k=k, modo=modo, eixo=eixo)

    # cada subpergunta ganha uma vaga a mais no contexto (até MAX_TRECHOS)
    k_final = min(k + len(subperguntas), config.MAX_TRECHOS)
    listas = [_buscar_simples(s, k=k_final, modo=modo, eixo=eixo) for s in subperguntas]
    listas.append(_buscar_simples(pergunta, k=k_final, modo=modo, eixo=eixo))

    vistos: set[str] = set()
    combinados: list[dict] = []
    for pos in range(k_final):
        for lista in listas:
            if pos < len(lista):
                c = lista[pos]
                if c["chunk_id"] not in vistos:
                    vistos.add(c["chunk_id"])
                    combinados.append(c)
                    if len(combinados) >= k_final:
                        return combinados
    return combinados


def buscar(pergunta: str, k: int = config.TOP_K, modo: str = "hibrido", eixo: str | None = None,
           decompor_pergunta: bool = True, backend: str = "auto") -> list[dict]:
    """modo: denso | bm25 | hibrido (RRF). Perguntas compostas usam LiquidAI/d1-omni-600M + LLM (qwen2.5:7b)."""
    from . import telemetria
    with telemetria.span("busca", "RETRIEVER", atributos={"rag.busca.modo": modo, "rag.busca.k": k, "rag.eixo": eixo},
                         entradas={"pergunta": telemetria.texto(pergunta)}) as sp:
        if not decompor_pergunta:
            trechos = _buscar_simples(pergunta, k=k, modo=modo, eixo=eixo)
        else:
            subperguntas = decompor(pergunta, backend=backend)
            sp.atributos({"rag.busca.subperguntas": len(subperguntas)})
            trechos = buscar_com_subperguntas(pergunta, subperguntas, k=k, modo=modo, eixo=eixo)
        sp.saidas({"chunk_ids": [t.get("chunk_id") for t in trechos], "doc_ids": [t.get("doc_id") for t in trechos]})
        return trechos
