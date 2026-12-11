"""O que te trava e plano do próximo semestre, sobre o grafo curricular (RF01, fluxo de disciplinas).

Tudo determinístico: sem LLM, sem persistência, sem dado de identidade (RNF02, RNF06). A entrada é
a mesma de ``POST /grafo/progresso`` (códigos aprovados e cursando), e a resposta cita o currículo
(RF03) e a oferta pública de turmas do SIGAA, quando usada.

- ``o_que_te_trava``: das disciplinas que faltam, quais seguram mais coisa adiante. O impacto é o
  número de disciplinas ainda não feitas que dependem dela (pré-requisitos confirmados, em cadeia).
- ``plano_semestre``: escolhe, entre as liberadas, as de maior impacto até o limite de créditos e,
  com a oferta de turmas, sem choque de horário. A explicação de cada escolha é montada por regra,
  e o aluno decide: é sugestão, não matrícula.
"""
from __future__ import annotations

from .grafo_curricular import GrafoCurricular
from .turmas import OfertaTurmas


def _impacto(grafo: GrafoCurricular, codigo: str, feitas: set[str]) -> list[str]:
    confirmados, _ = grafo.dependentes(codigo)
    return [c for c in confirmados if c not in feitas]


def o_que_te_trava(grafo: GrafoCurricular, aprovadas: set[str], cursando: set[str], limite: int = 5) -> list[dict]:
    feitas = aprovadas | cursando
    liberadas, _ = grafo.disciplinas_que_abrem(aprovadas)
    liberadas_set = set(liberadas)
    itens = []
    for codigo, d in grafo.disciplinas.items():
        if codigo in feitas:
            continue
        segura = _impacto(grafo, codigo, feitas)
        if not segura:
            continue
        confirmados, incertos = grafo.prerequisitos(codigo)
        faltam = sorted({a.origem for a in confirmados if not grafo._clausula_satisfeita(a, aprovadas)})
        itens.append(grafo._no_resumo(codigo) | {
            "impacto": len(segura),
            "segura": segura[:8],
            "liberada": codigo in liberadas_set,
            "falta_antes": faltam,
            # pré-requisito que a fonte não deixa claro: o aluno confere na coordenação
            "prerequisito_incerto": sorted({a.origem for a in incertos}),
        })
    itens.sort(key=lambda i: (-i["impacto"], not i["liberada"], i["semestre"], i["codigo"]))
    return itens[:limite]


def _minutos(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _choca(a: tuple[dict, ...], b: tuple[dict, ...]) -> bool:
    return any(x["dia"] == y["dia"] and _minutos(x["inicio"]) < _minutos(y["fim"]) and _minutos(y["inicio"]) < _minutos(x["fim"])
               for x in a for y in b)


def plano_semestre(grafo: GrafoCurricular, aprovadas: set[str], cursando: set[str],
                   oferta: OfertaTurmas | None = None, max_creditos: int = 24) -> dict:
    """Plano do próximo semestre supondo aprovação no que está cursando."""
    base = aprovadas | cursando
    liberadas, _ = grafo.disciplinas_que_abrem(base)
    candidatas = [c for c in liberadas if c not in base]
    impacto = {c: len(_impacto(grafo, c, base)) for c in candidatas}
    candidatas.sort(key=lambda c: (-impacto[c], grafo.disciplinas[c].semestre, c))

    escolhidas: list[dict] = []
    ficaram: list[dict] = []
    creditos = 0
    horarios: list[tuple[dict, ...]] = []
    for codigo in candidatas:
        d = grafo.disciplinas[codigo]
        if creditos + d.creditos > max_creditos:
            ficaram.append(grafo._no_resumo(codigo) | {"motivo": "passaria do limite de créditos"})
            continue
        turma = None
        if oferta is not None:
            turmas = oferta.por_codigo(codigo)
            # A oferta coletada é a dos departamentos da FCTE: sem turma lá (ex.: MAT), entra sem
            # horário conferido, com aviso. Com turmas, só entra se alguma não chocar.
            if turmas:
                turma = next((t for t in turmas if t.aulas and not any(_choca(t.aulas, h) for h in horarios)), None)
                if turma is None:
                    ficaram.append(grafo._no_resumo(codigo) | {"motivo": "todas as turmas chocam com o que já entrou"})
                    continue
                horarios.append(turma.aulas)
        creditos += d.creditos
        motivo = (f"libera {impacto[codigo]} disciplina(s) adiante" if impacto[codigo]
                  else f"do {d.semestre}º semestre da matriz, sem pré-requisito pendente")
        escolhidas.append(grafo._no_resumo(codigo) | {
            "impacto": impacto[codigo], "motivo": motivo,
            "turma": {"turma": turma.turma, "horarios": turma.formatar_horarios(), "local": turma.local} if turma else None,
            "aviso": "turma fora da oferta coletada da FCTE: confira o horário no SIGAA" if oferta is not None and turma is None else None,
        })

    explicacao = (
        f"Sugestão com {len(escolhidas)} disciplina(s) e {creditos} créditos, supondo aprovação no que você cursa agora. "
        "Escolhi primeiro as que destravam mais disciplinas adiante"
        + (", com turmas sem choque de horário na oferta pública do SIGAA." if oferta is not None else ".")
        + " Confira na matrícula: é sugestão, não reserva de vaga."
    ) if escolhidas else "Não encontrei disciplina liberada para sugerir com estes dados."
    return {
        "escolhidas": escolhidas,
        "ficaram_de_fora": ficaram[:10],
        "creditos": creditos,
        "max_creditos": max_creditos,
        "explicacao": explicacao,
        "fonte": grafo._fonte_dict(),
        "fonte_turmas": oferta.fonte_dict() if oferta is not None else None,
    }
