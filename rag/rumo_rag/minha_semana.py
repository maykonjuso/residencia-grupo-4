"""Planejamento semanal e alertas AI-first da funcionalidade Minha Semana (#59).

Integra as turmas do estudante (#60 / #56), o calendário acadêmico (#57),
os horários oficiais do RU Campus Gama (`F03`) e ganchos plugáveis para o
contrato de salas e rotas do Grupo 09, sem fabricar coordenadas nem tempos
de deslocamento quando o provedor espacial externo ainda não está conectado.
"""

from __future__ import annotations

from datetime import date, timedelta
import math
import re
from typing import Any, Callable
import unicodedata

from . import privacidade

DIAS_SEMANA_UTEIS: tuple[str, ...] = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
)

_DIAS_COMPLETOS: tuple[str, ...] = (*DIAS_SEMANA_UTEIS, "domingo")

_ALIAS_DIAS: dict[str, str] = {
    "seg": "segunda-feira",
    "segunda": "segunda-feira",
    "segunda-feira": "segunda-feira",
    "ter": "terça-feira",
    "terca": "terça-feira",
    "terca-feira": "terça-feira",
    "qua": "quarta-feira",
    "quarta": "quarta-feira",
    "quarta-feira": "quarta-feira",
    "qui": "quinta-feira",
    "quinta": "quinta-feira",
    "quinta-feira": "quinta-feira",
    "sex": "sexta-feira",
    "sexta": "sexta-feira",
    "sexta-feira": "sexta-feira",
    "sab": "sábado",
    "sabado": "sábado",
    "dom": "domingo",
    "domingo": "domingo",
}

FONTE_HORARIOS_RU: dict[str, Any] = {
    "doc_id": "F03",
    "titulo": "Unidades do RU e horários de funcionamento (inclui RU Gama/FCTE)",
    "orgao": "UnB · Diretoria do RU",
    "pagina": 1,
    "secao": "Campus Gama (FCTE)",
    "url": "https://ru.unb.br/unidades/",
}

TEXTO_EVIDENCIA_RU_GAMA = (
    "RU Campus Gama (FCTE): funciona de segunda-feira a sexta-feira, exceto feriados. "
    "Horários oficiais: Café da manhã 7h às 9h30; Almoço 11h às 14h30; Jantar 17h às 19h30."
)

HORARIOS_RU_GAMA: tuple[dict[str, Any], ...] = (
    {
        "chave": "cafe",
        "rotulo": "Café da manhã",
        "inicio": "07:00",
        "fim": "09:30",
        "inicio_min": 7 * 60,
        "fim_min": 9 * 60 + 30,
        "rotulo_oficial": "7h às 9h30",
    },
    {
        "chave": "almoco",
        "rotulo": "Almoço",
        "inicio": "11:00",
        "fim": "14:30",
        "inicio_min": 11 * 60,
        "fim_min": 14 * 60 + 30,
        "rotulo_oficial": "11h às 14h30",
    },
    {
        "chave": "jantar",
        "rotulo": "Jantar",
        "inicio": "17:00",
        "fim": "19:30",
        "inicio_min": 17 * 60,
        "fim_min": 19 * 60 + 30,
        "rotulo_oficial": "17h às 19h30",
    },
)

CONTRATO_MAPA_GRUPO09: dict[str, Any] = {
    "contrato": "adaptador_espacial_grupo09",
    "status": "pendente_contrato_salas",
    "campus_padrao": "FCTE",
    "origem_padrao": "portaria",
    "margem_seguranca_min_padrao": 4,
    "resolvedor_sala_conectado": False,
    "motor_rotas_conectado": False,
    "campos_sala": (
        "sala_sigaa",
        "mapeada",
        "predio",
        "coordenada",
        "url_mapa",
        "hash_mapa",
        "status",
    ),
    "campos_rota": (
        "origem",
        "destino",
        "tempo_caminhada_min",
        "margem_seguranca_min",
        "horario_saida",
    ),
}

LIMIAR_INTERVALO_APERTADO_MIN = 15
MIN_JANELA_RU_MIN = 45
MIN_SOBREPOSICAO_RU_MIN = 20

_FAIXA_HORARIO_RE = re.compile(
    r"^\s*(\d{1,2})\s*(?::|h)\s*(\d{2})?\s*(?:[-–—]|a|as|às)\s*(\d{1,2})\s*(?::|h)\s*(\d{2})?\s*$",
    re.I,
)


def _norm(texto: str) -> str:
    sem = unicodedata.normalize("NFKD", str(texto or "").casefold())
    return " ".join("".join(c for c in sem if not unicodedata.combining(c)).split())


def normalizar_dia_semana(dia: str | None, ref: date | None = None) -> str:
    """Normaliza dia da semana em português (`segunda-feira` .. `domingo`)."""
    base = ref or date.today()
    if not dia:
        return _DIAS_COMPLETOS[base.weekday()]
    bruto = _norm(dia)
    if bruto == "hoje":
        return _DIAS_COMPLETOS[base.weekday()]
    if bruto in ("amanha",):
        return _DIAS_COMPLETOS[(base + timedelta(days=1)).weekday()]
    return _ALIAS_DIAS.get(bruto, str(dia).strip().lower())


def parse_faixa_minutos(horario: str | None) -> tuple[int, int] | None:
    """Converte uma faixa como ``10:00–11:50`` ou ``10h às 11h50`` para minutos desde 00:00."""
    m = _FAIXA_HORARIO_RE.match(str(horario or ""))
    if not m:
        return None
    h1, m1, h2, m2 = m.groups()
    ini = int(h1) * 60 + int(m1 or 0)
    fim = int(h2) * 60 + int(m2 or 0)
    if not (0 <= ini < 1440 and 0 < fim <= 1440 and fim > ini):
        return None
    return (ini, fim)


def formatar_hhmm(minutos: int) -> str:
    """Formata minutos desde 00:00 no padrão ``HH:MM``."""
    ajustado = int(minutos) % 1440
    return f"{ajustado // 60:02d}:{ajustado % 60:02d}"


def formatar_hora_br(minutos: int) -> str:
    """Formata minutos desde 00:00 no padrão brasileiro ``9h50`` ou ``10h``."""
    ajustado = int(minutos) % 1440
    h, m = divmod(ajustado, 60)
    return f"{h}h{m:02d}" if m else f"{h}h"


def formatar_duracao(minutos: int) -> str:
    """Formata uma duração em minutos de forma compacta (ex.: ``15 min``, ``2h``, ``1h30``)."""
    total = max(0, int(minutos))
    if total < 60:
        return f"{total} min"
    horas, resto = divmod(total, 60)
    return f"{horas}h{resto:02d}" if resto else f"{horas}h"


def calcular_horario_saida(
    inicio_aula_min: int,
    tempo_caminhada_min: int | float | None,
    margem_seguranca_min: int = 4,
    origem: str = "portaria",
) -> dict[str, Any] | None:
    """Calcula horário conservador de saída quando há tempo de rota fornecido pelo Grupo 09.

    Arredonda o tempo de caminhada para cima (a favor do estudante) e desconta a
    margem de segurança, explicitando a origem assumida (padrão: ``portaria``).
    Retorna ``None`` se ``tempo_caminhada_min`` não for informado.
    """
    if tempo_caminhada_min is None:
        return None
    try:
        bruto = float(tempo_caminhada_min)
    except (TypeError, ValueError):
        return None
    if math.isnan(bruto) or math.isinf(bruto) or bruto < 0:
        return None

    caminhada_arred = int(math.ceil(bruto))
    margem = max(0, int(margem_seguranca_min))
    origem_limpa = " ".join(str(origem or "").split()) or "portaria"
    antecedencia_min = caminhada_arred + margem
    saida_min = (int(inicio_aula_min) - antecedencia_min) % 1440
    return {
        "origem": origem_limpa,
        "suposicao_origem": (
            f"Considerando saída a partir da {origem_limpa} (origem padrão quando não informada)."
        ),
        "inicio_aula": formatar_hhmm(inicio_aula_min),
        "inicio_aula_br": formatar_hora_br(inicio_aula_min),
        "tempo_caminhada_min": caminhada_arred,
        "margem_seguranca_min": margem,
        "antecedencia_total_min": antecedencia_min,
        "horario_saida": formatar_hhmm(saida_min),
        "horario_saida_br": formatar_hora_br(saida_min),
        "arredondado_a_favor": True,
    }


def resolver_sala_no_mapa(
    sala: str | None,
    resolvedor_sala: Callable[[str], dict[str, Any] | None] | None = None,
) -> dict[str, Any]:
    """Aplica o contrato plugável de sala -> mapa/prédio sem inventar coordenadas."""
    sala_limpa = " ".join(str(sala or "").split())
    if not sala_limpa or sala_limpa.lower() in ("não informada", "nao informada"):
        return {
            "sala_sigaa": "",
            "mapeada": False,
            "predio": None,
            "coordenada": None,
            "url_mapa": None,
            "hash_mapa": None,
            "status": "nao_informada",
        }

    base = {
        "sala_sigaa": sala_limpa,
        "mapeada": False,
        "predio": None,
        "coordenada": None,
        "url_mapa": None,
        "hash_mapa": None,
        "status": "pendente_contrato_grupo09",
    }
    if resolvedor_sala is None:
        return base

    try:
        retorno = resolvedor_sala(sala_limpa)
    except Exception:
        return {**base, "status": "erro_provedor_mapa"}

    if not isinstance(retorno, dict):
        return {**base, "status": "nao_encontrada_grupo09"}

    predio = str(retorno.get("predio") or "").strip() or None
    coordenada = retorno.get("coordenada")
    url_mapa = str(retorno.get("url_mapa") or "").strip() or None
    hash_mapa = str(retorno.get("hash_mapa") or "").strip() or None
    if not url_mapa and hash_mapa:
        url_mapa = hash_mapa if hash_mapa.startswith(("/", "http", "#")) else f"/#{hash_mapa}"

    mapeada = bool(retorno.get("mapeada", bool(predio or coordenada or url_mapa or hash_mapa)))
    return {
        "sala_sigaa": sala_limpa,
        "mapeada": mapeada,
        "predio": predio,
        "coordenada": coordenada,
        "url_mapa": url_mapa,
        "hash_mapa": hash_mapa,
        "status": "mapeada" if mapeada else "nao_encontrada_grupo09",
    }


def _resolver_nome_disciplina(codigo: str) -> str:
    cod = str(codigo or "").strip().upper()
    if not cod:
        return ""
    try:
        from .grafo_curricular import carregar_repositorio_grafos

        repo = carregar_repositorio_grafos()
        for grafo in repo.curriculos.values():
            disc = grafo.disciplinas.get(cod)
            if disc is not None and disc.nome:
                return disc.nome
    except Exception:
        pass
    return cod


def coletar_aulas_dia(
    perfil_limpo: dict[str, Any] | None,
    dia_norm: str,
    *,
    oferta: Any = None,
    resolvedor_sala: Callable[[str], dict[str, Any] | None] | None = None,
) -> tuple[list[dict[str, Any]], list[str], bool, Any]:
    """Extrai e ordena as aulas de um dia a partir de perfil sanitizado + oferta SIGAA."""
    perfil_dict = perfil_limpo or {}
    aulas_brutas = perfil_dict.get("aulas") or []
    discs_brutas = perfil_dict.get("disciplinas") or []
    turmas_brutas = perfil_dict.get("turmas") or []

    dia_cmp = _norm(dia_norm)
    dia_prefixo = dia_cmp.split("-")[0]
    aulas_dia: list[dict[str, Any]] = []
    avisos: list[str] = []
    usou_sigaa = False
    oferta_ref = oferta
    para_hidratar: list[dict[str, str]] = list(turmas_brutas)

    for a in aulas_brutas:
        if not _norm(str(a.get("dia") or "")).startswith(dia_prefixo):
            continue
        cod = str(a.get("codigo") or "").strip().upper()
        nome = str(a.get("disciplina") or a.get("nome") or "").strip() or _resolver_nome_disciplina(cod)
        aulas_dia.append({
            "dia": str(a.get("dia") or dia_norm),
            "horario": str(a.get("horario") or "").strip(),
            "codigo": cod,
            "turma": str(a.get("turma") or "").strip(),
            "disciplina": nome,
            "sala": str(a.get("sala") or "").strip(),
            "origem": "PERFIL",
        })

    for d in discs_brutas:
        cod = d["codigo"]
        horario_raw = d.get("horario", "")
        if horario_raw:
            nome_disc = _resolver_nome_disciplina(cod)
            for slot in privacidade.decodificar_horario_sigaa(horario_raw):
                if not _norm(slot["dia"]).startswith(dia_prefixo):
                    continue
                aulas_dia.append({
                    "dia": slot["dia"],
                    "horario": slot["horario"],
                    "codigo": cod,
                    "turma": d.get("turma", ""),
                    "disciplina": nome_disc,
                    "sala": d.get("sala", ""),
                    "origem": "PERFIL",
                })
        else:
            para_hidratar.append({"codigo": cod, "turma": d.get("turma", "")})

    if para_hidratar:
        try:
            if oferta_ref is None:
                from .turmas import carregar_oferta_turmas

                oferta_ref = carregar_oferta_turmas()
            aulas_sigaa, avisos_sigaa, usou_sigaa = oferta_ref.hidratar_perfil(
                {"turmas": para_hidratar}, dia=dia_norm
            )
            aulas_dia.extend(aulas_sigaa)
            avisos.extend(avisos_sigaa)
        except FileNotFoundError as exc:
            avisos.append(str(exc))

    for aula in aulas_dia:
        faixa = parse_faixa_minutos(aula.get("horario"))
        aula["inicio_min"] = faixa[0] if faixa else None
        aula["fim_min"] = faixa[1] if faixa else None
        aula["mapa"] = resolver_sala_no_mapa(aula.get("sala"), resolvedor_sala=resolvedor_sala)

    aulas_dia.sort(
        key=lambda a: (
            a["inicio_min"] is None,
            a["inicio_min"] if a["inicio_min"] is not None else 0,
            a.get("horario", ""),
            a.get("codigo", ""),
            a.get("turma", ""),
        )
    )
    return aulas_dia, avisos, usou_sigaa, oferta_ref


def _extrair_tempo_caminhada(
    calculador_rota: Callable[[str, dict[str, Any]], dict[str, Any] | float | int | None] | None,
    origem: str,
    aula: dict[str, Any],
) -> tuple[int | float | None, str, str | None]:
    if calculador_rota is None:
        return None, origem, None
    try:
        res = calculador_rota(origem, aula)
    except Exception:
        return None, origem, None
    if isinstance(res, (int, float)) and not isinstance(res, bool):
        return res, origem, None
    if isinstance(res, dict):
        tempo = res.get("tempo_caminhada_min", res.get("minutos"))
        origem_resp = str(res.get("origem") or origem).strip() or origem
        url_rota = str(res.get("url_rota") or "").strip() or None
        return tempo, origem_resp, url_rota
    return None, origem, None


def _avaliar_janelas_ru(
    dia_norm: str,
    com_faixa: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Cruza janelas entre aulas com os horários oficiais do RU Campus Gama (`F03`)."""
    dia_cmp = _norm(dia_norm)
    if dia_cmp in ("sabado", "domingo"):
        return []

    janelas: list[dict[str, Any]] = []
    for anterior, proxima in zip(com_faixa, com_faixa[1:]):
        fim_ant = int(anterior["fim_min"])
        ini_prox = int(proxima["inicio_min"])
        janela_min = ini_prox - fim_ant
        if janela_min < MIN_JANELA_RU_MIN:
            continue

        for refeicao in HORARIOS_RU_GAMA:
            sobrep_ini = max(fim_ant, int(refeicao["inicio_min"]))
            sobrep_fim = min(ini_prox, int(refeicao["fim_min"]))
            if sobrep_fim - sobrep_ini < MIN_SOBREPOSICAO_RU_MIN:
                continue
            janelas.append({
                "tipo": "janela_ru",
                "janela_inicio": formatar_hhmm(fim_ant),
                "janela_inicio_br": formatar_hora_br(fim_ant),
                "janela_fim": formatar_hhmm(ini_prox),
                "janela_fim_br": formatar_hora_br(ini_prox),
                "janela_duracao_min": janela_min,
                "janela_duracao": formatar_duracao(janela_min),
                "refeicao": refeicao["chave"],
                "refeicao_rotulo": refeicao["rotulo"],
                "ru_horario_oficial": refeicao["rotulo_oficial"],
                "sobreposicao_min": sobrep_fim - sobrep_ini,
                "fonte": "F03",
                "mensagem": (
                    f"Você tem {formatar_duracao(janela_min)} de janela "
                    f"({formatar_hora_br(fim_ant)} às {formatar_hora_br(ini_prox)}) na {dia_norm} "
                    f"e o RU Gama abre para {refeicao['rotulo'].lower()} das {refeicao['rotulo_oficial']}."
                ),
            })
            break
    return janelas


def gerar_insights_dia(
    dia_norm: str,
    aulas_dia: list[dict[str, Any]],
    *,
    consulta_calendario: dict[str, Any] | None = None,
    calculador_rota: Callable[[str, dict[str, Any]], dict[str, Any] | float | int | None] | None = None,
    origem_deslocamento: str = "portaria",
    margem_seguranca_min: int = 4,
) -> dict[str, Any]:
    """Gera alertas proativos (AI-first) para um dia da semana."""
    insights: list[dict[str, Any]] = []
    fontes_extras: list[str] = []
    bloqueado_calendario = False

    if isinstance(consulta_calendario, dict):
        status_cal = consulta_calendario.get("status")
        d_br = consulta_calendario.get("data_br") or ""
        dia_sem = consulta_calendario.get("dia_semana") or dia_norm
        bloqueado_calendario = bool(consulta_calendario.get("bloqueia_agenda"))
        if status_cal == "feriado":
            feriado_info = consulta_calendario.get("feriado") or {}
            nome_fer = feriado_info.get("nome") or "feriado registrado"
            if aulas_dia:
                cods = ", ".join(a.get("codigo") or a.get("disciplina") for a in aulas_dia)
                msg = (
                    f"Em {d_br} ({dia_sem}) é feriado ({nome_fer}): "
                    f"suas aulas regulares cadastradas ({cods}) não ocorrem nesta data."
                )
            else:
                msg = (
                    f"Em {d_br} ({dia_sem}) é feriado ({nome_fer}): "
                    "não há aulas nem expediente acadêmico na UnB."
                )
            insights.append({
                "tipo": "feriado_sem_aula",
                "severidade": "alerta",
                "data_br": d_br,
                "status_calendario": status_cal,
                "fonte": "calendario",
                "mensagem": msg,
            })
            fontes_extras.append("calendario")
        elif status_cal in ("fora_periodo_aulas", "domingo"):
            insights.append({
                "tipo": "sem_aula_calendario",
                "severidade": "alerta",
                "data_br": d_br,
                "status_calendario": status_cal,
                "fonte": "calendario",
                "mensagem": consulta_calendario.get("resumo")
                or f"Não há aulas regulares em {d_br} ({dia_sem}).",
            })
            fontes_extras.append("calendario")
        elif status_cal == "ponto_facultativo":
            pf = consulta_calendario.get("ponto_facultativo") or {}
            nome_pf = pf.get("nome") or "ponto facultativo"
            insights.append({
                "tipo": "ponto_facultativo",
                "severidade": "atencao",
                "data_br": d_br,
                "status_calendario": status_cal,
                "fonte": "calendario",
                "mensagem": (
                    f"Em {d_br} ({dia_sem}) há ponto facultativo ({nome_pf}); "
                    "confirme com o docente ou unidade se a aula será mantida."
                ),
            })
            fontes_extras.append("calendario")

    if bloqueado_calendario or not aulas_dia:
        return {
            "insights": insights,
            "saida_recomendada": None,
            "intervalos_apertados": [],
            "janelas_ru": [],
            "fontes_extras": fontes_extras,
            "bloqueado_por_calendario": bloqueado_calendario,
        }

    com_faixa = [a for a in aulas_dia if a.get("inicio_min") is not None and a.get("fim_min") is not None]
    saida_recomendada: dict[str, Any] | None = None

    if com_faixa:
        primeira = com_faixa[0]
        tempo_cam, origem_efetiva, url_rota = _extrair_tempo_caminhada(
            calculador_rota, origem_deslocamento, primeira
        )
        calc = calcular_horario_saida(
            int(primeira["inicio_min"]),
            tempo_cam,
            margem_seguranca_min=margem_seguranca_min,
            origem=origem_efetiva,
        )
        if calc is not None:
            sala_lbl = primeira.get("sala") or "sala não informada"
            calc["disciplina"] = primeira.get("disciplina") or primeira.get("codigo") or ""
            calc["codigo"] = primeira.get("codigo") or ""
            calc["sala"] = sala_lbl
            calc["url_rota"] = url_rota or (primeira.get("mapa") or {}).get("url_mapa")
            saida_recomendada = calc
            insights.append({
                "tipo": "saida_antecipada",
                "severidade": "info",
                "fonte": "motor_rotas_grupo09",
                "dados": calc,
                "mensagem": (
                    f"Na {dia_norm} você começa às {calc['inicio_aula_br']} "
                    f"em {sala_lbl} ({calc['codigo'] or calc['disciplina']}). "
                    f"Da {calc['origem']} são {calc['tempo_caminhada_min']} min de caminhada — "
                    f"saia {calc['horario_saida_br']} (margem de {calc['margem_seguranca_min']} min; "
                    f"{calc['suposicao_origem'].lower()})."
                ),
            })

    intervalos_apertados: list[dict[str, Any]] = []
    for anterior, proxima in zip(com_faixa, com_faixa[1:]):
        intervalo = int(proxima["inicio_min"]) - int(anterior["fim_min"])
        if not (0 <= intervalo <= LIMIAR_INTERVALO_APERTADO_MIN):
            continue
        sala_a = anterior.get("sala") or "sala não informada"
        sala_b = proxima.get("sala") or "sala não informada"
        pred_a = (anterior.get("mapa") or {}).get("predio")
        pred_b = (proxima.get("mapa") or {}).get("predio")

        if pred_a and pred_b:
            if pred_a == pred_b:
                continue
            predios_distintos: bool | None = True
            msg = (
                f"Suas aulas seguidas ({anterior.get('codigo') or anterior.get('disciplina')} "
                f"em {sala_a} [{pred_a}] e {proxima.get('codigo') or proxima.get('disciplina')} "
                f"em {sala_b} [{pred_b}]) são em prédios diferentes, com {intervalo} min de intervalo. "
                "É apertado."
            )
        else:
            if _norm(sala_a) == _norm(sala_b):
                continue
            predios_distintos = None
            msg = (
                f"Intervalo de {intervalo} min entre "
                f"{anterior.get('codigo') or anterior.get('disciplina')} ({sala_a}) e "
                f"{proxima.get('codigo') or proxima.get('disciplina')} ({sala_b}); "
                "se ficarem em prédios diferentes (mapeamento Grupo 09 pendente), o deslocamento será apertado."
            )

        item_int = {
            "tipo": "intervalo_apertado",
            "severidade": "atencao",
            "intervalo_min": intervalo,
            "predios_distintos": predios_distintos,
            "aula_anterior": anterior.get("codigo") or anterior.get("disciplina"),
            "sala_anterior": sala_a,
            "predio_anterior": pred_a,
            "proxima_aula": proxima.get("codigo") or proxima.get("disciplina"),
            "proxima_sala": sala_b,
            "proximo_predio": pred_b,
            "mensagem": msg,
        }
        intervalos_apertados.append(item_int)
        insights.append(item_int)

    janelas_ru = _avaliar_janelas_ru(dia_norm, com_faixa)
    if janelas_ru:
        fontes_extras.append("F03")
        for janela in janelas_ru:
            insights.append({
                "tipo": "janela_ru",
                "severidade": "info",
                "fonte": "F03",
                "dados": janela,
                "mensagem": janela["mensagem"],
            })

    return {
        "insights": insights,
        "saida_recomendada": saida_recomendada,
        "intervalos_apertados": intervalos_apertados,
        "janelas_ru": janelas_ru,
        "fontes_extras": list(dict.fromkeys(fontes_extras)),
        "bloqueado_por_calendario": False,
    }


def _inicio_semana_segunda(data_ref: date) -> date:
    return data_ref - timedelta(days=data_ref.weekday())


def montar_semana(
    perfil: dict[str, Any] | None,
    *,
    data_referencia: date | None = None,
    oferta: Any = None,
    calendario_acad: Any = None,
    resolvedor_sala: Callable[[str], dict[str, Any] | None] | None = None,
    calculador_rota: Callable[[str, dict[str, Any]], dict[str, Any] | float | int | None] | None = None,
    origem_deslocamento: str = "portaria",
    margem_seguranca_min: int = 4,
) -> dict[str, Any]:
    """Monta a visão semanal completa (`segunda-feira` a `sábado`) com aulas, salas e insights."""
    perfil_limpo = privacidade.sanitizar_perfil_contexto(perfil)
    tem_perfil = bool(
        perfil_limpo
        and (
            perfil_limpo.get("aulas")
            or perfil_limpo.get("disciplinas")
            or perfil_limpo.get("turmas")
        )
    )

    cal_ref = calendario_acad
    if cal_ref is None and data_referencia is not None:
        try:
            from .calendario import carregar_calendario

            cal_ref = carregar_calendario()
        except Exception:
            cal_ref = None

    segunda_ref = _inicio_semana_segunda(data_referencia) if data_referencia is not None else None
    dias_lista: list[dict[str, Any]] = []
    avisos_gerais: list[str] = []
    usou_sigaa_geral = False

    for idx, dia_nome in enumerate(DIAS_SEMANA_UTEIS):
        data_dia = (segunda_ref + timedelta(days=idx)) if segunda_ref is not None else None
        consulta_cal = cal_ref.consultar_data(data_dia) if (cal_ref is not None and data_dia is not None) else None

        if tem_perfil:
            aulas_dia, avisos_dia, usou_sigaa, oferta_ref = coletar_aulas_dia(
                perfil_limpo,
                dia_nome,
                oferta=oferta,
                resolvedor_sala=resolvedor_sala,
            )
            if oferta is None and oferta_ref is not None:
                oferta = oferta_ref
            usou_sigaa_geral = usou_sigaa_geral or usou_sigaa
            for av in avisos_dia:
                if av not in avisos_gerais:
                    avisos_gerais.append(av)
        else:
            aulas_dia = []

        analise = gerar_insights_dia(
            dia_nome,
            aulas_dia,
            consulta_calendario=consulta_cal,
            calculador_rota=calculador_rota,
            origem_deslocamento=origem_deslocamento,
            margem_seguranca_min=margem_seguranca_min,
        )
        dia_sem_aula = bool(tem_perfil and (not aulas_dia or analise["bloqueado_por_calendario"]))

        dias_lista.append({
            "dia": dia_nome,
            "data": data_dia.isoformat() if data_dia is not None else None,
            "data_br": data_dia.strftime("%d/%m/%Y") if data_dia is not None else None,
            "tem_aula": bool(aulas_dia) and not analise["bloqueado_por_calendario"],
            "dia_sem_aula": dia_sem_aula,
            "mensagem_dia_sem_aula": (
                f"Sem aulas programadas para {dia_nome}."
                if dia_sem_aula and not analise["bloqueado_por_calendario"]
                else (analise["insights"][0]["mensagem"] if dia_sem_aula and analise["insights"] else None)
            ),
            "aulas": aulas_dia,
            "insights": analise["insights"],
            "saida_recomendada": analise["saida_recomendada"],
            "intervalos_apertados": analise["intervalos_apertados"],
            "janelas_ru": analise["janelas_ru"],
            "calendario": consulta_cal,
        })

    return {
        "tem_perfil": tem_perfil,
        "hidratado_sigaa": usou_sigaa_geral,
        "data_referencia": data_referencia.isoformat() if data_referencia is not None else None,
        "semana": {
            "inicio": segunda_ref.isoformat() if segunda_ref is not None else None,
            "fim": (segunda_ref + timedelta(days=5)).isoformat() if segunda_ref is not None else None,
        },
        "dias": dias_lista,
        "avisos": avisos_gerais,
        "contrato_mapa": {
            **CONTRATO_MAPA_GRUPO09,
            "origem_padrao": origem_deslocamento,
            "margem_seguranca_min_padrao": margem_seguranca_min,
            "resolvedor_sala_conectado": resolvedor_sala is not None,
            "motor_rotas_conectado": calculador_rota is not None,
        },
        "fonte_ru": dict(FONTE_HORARIOS_RU),
        "persistido_em_servidor": False,
        "enviado_llm_externo": False,
    }


# ---------------------------------------------------------------- regras do RU na semana
# Cruza as janelas de refeição da semana (acima) com o cardápio oficial publicado pela DRU (F56) e
# com os alergênicos que o perfil pede para evitar. Só regra e fonte: nada vai a LLM (RNF02), nada
# é guardado (RNF06), e sem cardápio da semana a regra se cala em vez de supor (RF04).

def regras_ru_semana(
    dias: list[dict[str, Any]],
    cardapio_semana: dict[str, Any] | None,
    alergenicos_evitar: list[str] | tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    if not cardapio_semana:
        return []
    evitar = {_norm(a) for a in alergenicos_evitar if str(a).strip()}
    por_dia = {(r.get("data"), r.get("refeicao")): r for r in cardapio_semana.get("refeicoes") or []}
    fonte = cardapio_semana.get("fonte") or {}
    regras: list[dict[str, Any]] = []
    for dia in dias:
        data = dia.get("data")
        if not data:
            continue
        janelas = [i for i in dia.get("insights") or [] if i.get("tipo") == "janela_ru" and i.get("refeicao") in ("almoco", "jantar")]
        for janela in janelas:
            refeicao = por_dia.get((data, janela["refeicao"]))
            if not refeicao:
                continue
            principais = [o for c in refeicao.get("compartimentos") or [] if c.get("slot") == "principal" for o in c.get("opcoes") or []]
            seguros = [o["nome"] for o in principais if not ({_norm(a) for a in o.get("alergenicos") or []} & evitar)]
            if not principais:
                continue
            if evitar and not seguros:
                msg = (f"{dia['dia'].capitalize()}: na janela do {janela['refeicao_rotulo'].lower()} todos os pratos principais do RU "
                       f"têm algo que você evita. Vale levar comida ou conferir no balcão.")
                nivel = "alerta"
            else:
                msg = (f"{dia['dia'].capitalize()}: dá para {janela['refeicao_rotulo'].lower()} no RU "
                       f"({janela['janela_inicio_br']} às {janela['janela_fim_br']}). Prato principal: {', '.join(seguros[:2])}.")
                nivel = "info"
            regras.append({"tipo": "ru_semana", "nivel": nivel, "dia": dia["dia"], "data": data,
                           "refeicao": janela["refeicao"], "opcoes_seguras": seguros, "mensagem": msg,
                           "fonte": {"doc_id": fonte.get("doc_id"), "url": fonte.get("url")}})
        # Dia de aula sem janela de almoço: avisa uma vez (o RU não abre fora do horário oficial).
        if dia.get("tem_aula") and not any(j["refeicao"] == "almoco" for j in janelas) and (data, "almoco") in por_dia:
            regras.append({"tipo": "ru_semana", "nivel": "atencao", "dia": dia["dia"], "data": data, "refeicao": "almoco",
                           "opcoes_seguras": [], "fonte": {"doc_id": "F03"},
                           "mensagem": f"{dia['dia'].capitalize()}: suas aulas não deixam janela no horário do almoço do RU."})
    return regras
