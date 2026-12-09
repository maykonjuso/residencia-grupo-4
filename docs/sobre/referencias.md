# Referências

## Material da disciplina

- Challenge 2 · CBL Deck: Big Idea *Qualidade de Vida*, Challenge Statement, restrições e roadmap das 7 semanas.
- Enunciado da Entrega da Semana 2: *Base de conhecimento + protótipo de RAG* (mentor Jefferson Viana Fonseca Abreu).
- KREUZBERGER, D.; KÜHL, N.; HIRSCHL, S. *Machine Learning Operations (MLOps): Overview, Definition, and Architecture*. IEEE Access, 2023. (e slides "MLOps: dos requisitos à produção", Prof. Isaque Alves, FCTE/UnB)
- TOBIN, J. *LLMOps: Deployment and Learning in Production*. LLM Bootcamp 2023, The Full Stack. (slides e infográfico de diagramas)
- SAUCEDO, A. *Production ML across 2015–2035: A Journey into the Past & the Future*. PyCon DE & PyData 2026.
- JASAPARA, A.; ZHANG, Y.; BRADLEY, J. *Exploring MLOps and LLMOps: Architectures and Best Practices*. Data + AI Summit 2024 (Databricks).
- IBM Technology. *LLMOps explicado* (vídeo, 2024) e infográfico *DevOps × MLOps × LLMOps*.

## Técnicas usadas no protótipo

- LEWIS, P. et al. *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks*. NeurIPS, 2020.
- CHEN, J. et al. *BGE M3-Embedding: Multi-Lingual, Multi-Functionality, Multi-Granularity Text Embeddings Through Self-Knowledge Distillation*. 2024. (modelo BAAI/bge-m3)
- WANG, L. et al. *Multilingual E5 Text Embeddings: A Technical Report*. 2024. (modelo intfloat/multilingual-e5-base)
- ROBERTSON, S.; ZARAGOZA, H. *The Probabilistic Relevance Framework: BM25 and Beyond*. 2009.
- CORMACK, G.; CLARKE, C.; BÜTTCHER, S. *Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods*. SIGIR, 2009.
- MALKOV, Y.; YASHUNIN, D. *Efficient and robust approximate nearest neighbor search using Hierarchical Navigable Small World graphs*. 2018. (HNSW, usado pelo ChromaDB)
- QWEN TEAM. *Qwen2.5 Technical Report*. 2024.
- DETTMERS, T. et al. *QLoRA: Efficient Finetuning of Quantized LLMs*. 2023. (quantização NF4, usada na inferência em 4 bits)
- ES, S. et al. *RAGAS: Automated Evaluation of Retrieval Augmented Generation*. EACL, 2024. (Tríade do RAG e fidelidade factual)
- GAO, T. et al. *Enabling Large Language Models to Generate Text with Citations* (ALCE Benchmark). EMNLP, 2023. (precisão e cobertura de citações `[n]`)
- CHEN, J. et al. *Benchmarking Large Language Models in Retrieval-Augmented Generation* (RGB Benchmark). AAAI, 2024. (rejeição negativa e integração de informação multi-hop)

## Fontes da base de conhecimento

Os 58 documentos cadastrados, com URL e data, estão em [Base de conhecimento](../entrega-2/base-de-conhecimento.md) e em `rag/catalogo.yaml`. Destes, 56 estão indexados nos 2.001 chunks de `rag/dados/chunks.jsonl` (ficam fora do índice `F56`, em `cardapio_semanal.json`, e `F60`, usada pelo grafo curricular). O catálogo tem ainda entradas em `fontes_de_coleta` para descoberta de novos cardápios e coleta SIGAA, não contadas como documento da base.
