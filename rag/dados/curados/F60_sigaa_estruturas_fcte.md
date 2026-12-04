# Estruturas curriculares e fichas de componentes da FCTE — SIGAA (consulta pública)

Fonte: consultas públicas do SIGAA/UnB (sem autenticação) em `https://sigaa.unb.br/sigaa/public/curso/curriculo.jsf` e `https://sigaa.unb.br/sigaa/public/componentes/busca_componentes.jsf`, coletadas em 02/12/2026 com requisições sequenciais e pausa educada (`python -m rumo_rag.coleta estrutura` e `componente`, Issue #82).

## Estruturas curriculares coletadas (5 cursos de graduação da FCTE)

| Curso | Matriz SIGAA | Entrada em vigor | Situação no SIGAA | CH total mínima (créditos) | Componentes nos níveis | Snapshot JSON |
|---|---|---|---|---:|---:|---|
| Engenharia de Software | `6360/2` | `2024.2` | Ativa | 3.525h (235 cr) | 46 | `dados/sigaa/software-2024-2.json` |
| Engenharia de Software | `6360/1` | `2017.1` | Inativa (pré-2024/2) | 3.480h (232 cr) | 54 | `dados/sigaa/software-2017-1.json` |
| Engenharia Aeroespacial | `60836/3` | `2026.1` | Ativa | 3.900h (260 cr) | 51 | `dados/sigaa/aeroespacial-2026-1.json` |
| Engenharia Eletrônica | `6131/3` | `2025.1` | Ativa | 3.795h (253 cr) | 55 | `dados/sigaa/eletronica-2025-1.json` |
| Engenharia Automotiva | `6297/3` | `2027.1` | Ativa | 3.930h (262 cr) | 56 | `dados/sigaa/automotiva-2027-1.json` |
| Engenharia Automotiva | `6297/2` | `2021.2` | Inativa (2018–2026 em F19) | 3.855h (257 cr) | 51 | `dados/sigaa/automotiva-2021-2.json` |
| Engenharia de Energia | `6289/2` | `2024.2` | Ativa | 3.735h (249 cr) | 51 | `dados/sigaa/energia-2024-2.json` |
| Engenharia de Energia | `6289/1` | `2018.1` | Ativa (pré-2024/2) | 3.735h (249 cr) | 57 | `dados/sigaa/energia-2018-1.json` |

Todas as 174 fichas únicas de componentes curriculares (incluindo departamentos externos `CIC`, `ENM`, `IFD`, `IQD`, `MAT` e componentes inativos acessados pelo relatório público da estrutura) foram coletadas sem falhas (`falhas_de_coleta: []`) e integradas deterministicamente ao grafo curricular `rag/dados/grafo_curricular.json`.
