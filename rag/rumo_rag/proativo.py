"""Milton Proativo — cartão único de contexto por hora, dia e perfil (Issue #65).

Regras inegociáveis da Issue #65:
1. No máximo um cartão por abertura (`cartao` ou `None`).
2. Todo cartão é dispensável/silenciável (`dispensavel=True` + `chave_dispensa` por dia).
3. Nenhuma invenção: todo cartão cita a fonte oficial; sem dado confiável, `cartao=None`.
4. Nunca empurra dados sensíveis (nota, reprovação, IRA ou situação financeira).
5. Decisão 100% por regras determinísticas (sem chamadas a LLM e sem latência externa).
"""
from __future__ import annotations

from datetime import date, datetime, time as time_cls, timedelta
import re
from typing import Any

from . import calendario, minha_semana, privacidade
from .agentes import ferramentas
from .coleta import cardapio
from .texto import DIAS_SEMANA, normalizar_texto as _norm

FONTE_HORARIOS_RU: dict[str, Any] = {
    "doc_id": "F03",
    "titulo": "Unidades do RU e horários de funcionamento (inclui RU Gama/FCTE)",
    "orgao": "UnB · Diretoria do RU",
    "pagina": 1,
    "url": "https://ru.unb.br/unidades/",
}

# Horários oficiais de dias úteis do RU Campus Gama (F03): (inicio_min, fim_min, rotulo, horario_txt)
_REFEICOES_RU_UTEIS: tuple[tuple[str, int, int, str, str], ...] = (
    ("cafe", 7 * 60, 9 * 60 + 30, "Café da manhã", "07h00 às 09h30"),
    ("almoco", 11 * 60, 14 * 60 + 30, "Almoço", "11h00 às 14h30"),
    ("jantar", 17 * 60, 19 * 60 + 30, "Jantar", "17h00 às 19h30"),
)

_TRILHAS_VALIDAS = {
    "padrao": "padrao",
    "tradicional": "padrao",
    "ovolacto": "ovolacto",
    "ovolactovegetariano": "ovolacto",
    "vegetariano": "ovolacto",
    "vegano": "vegano",
    "vegetariano estrito": "vegano",
    "vegetariano_estrito": "vegano",
}

_ROTULO_TRILHA = {
    "padrao": "padrão",
    "ovolacto": "ovolactovegetariana",
    "vegano": "vegetariana estrita (vegana)",
}


def _parse_hora_min(hora_str: str | None) -> int:
    if not hora_str:
        agora = datetime.now()
        return agora.hour * 60 + agora.minute
    m = re.fullmatch(r"\s*(\d{1,2})[:h](\d{2})\s*", str(hora_str))
    if not m:
        raise ValueError(f"Hora inválida: {hora_str!r}. Use o formato HH:MM.")
    h, mn = int(m.group(1)), int(m.group(2))
    if not (0 <= h <= 23 and 0 <= mn <= 59):
        raise ValueError(f"Hora fora do intervalo válido: {hora_str!r}.")
    return h * 60 + mn


def _normalizar_trilha(trilha: str | None) -> str:
    chave = _norm(trilha or "padrao")
    return _TRILHAS_VALIDAS.get(chave, "padrao")


def _prato_principal_da_trilha(
    refeicao_dict: dict[str, Any],
    trilha: str,
    alergenicos_evitar: set[str],
) -> tuple[str | None, list[str]]:
    """Extrai o prato principal da trilha escolhida sem ignorar alertas de alergênicos."""
    alertas_alerg: list[str] = []
    candidato_fallback: str | None = None
    for comp in refeicao_dict.get("compartimentos", []):
        nome_comp = _norm(comp.get("compartimento") or comp.get("nome") or "")
        if nome_comp and "prato principal" not in nome_comp and "proteina" not in nome_comp:
            continue
        for op in comp.get("opcoes", []):
            tr_op = _normalizar_trilha(op.get("trilha")) if op.get("trilha") and op.get("trilha") != "todas" else None
            if tr_op != trilha:
                continue
            alergs = {_norm(a) for a in (op.get("alergenicos") or [])}
            conflitos = sorted(alergs & alergenicos_evitar)
            nome = str(op.get("nome") or "").strip()
            if not nome:
                continue
            if not conflitos:
                return nome, []
            candidato_fallback = candidato_fallback or nome
            alertas_alerg.extend(conflitos)
    return candidato_fallback, sorted(set(alertas_alerg))


def _dedup_fontes(fontes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    vistas: set[tuple[Any, Any, Any]] = set()
    saida: list[dict[str, Any]] = []
    for f in fontes:
        doc_id = f.get("doc_id")
        if not doc_id:
            continue
        chave = (doc_id, f.get("pagina"), f.get("url"))
        if chave in vistas:
            continue
        vistas.add(chave)
        saida.append({
            "doc_id": doc_id,
            "titulo": f.get("titulo") or "",
            "orgao": f.get("orgao") or "",
            "pagina": f.get("pagina") if f.get("pagina") is not None else 1,
            "url": f.get("url") or "",
        })
    return saida


def gerar_cartao_proativo(
    *,
    data_referencia: date | None = None,
    hora: str | None = None,
    trilha: str | None = "padrao",
    alergenicos_evitar: list[str] | tuple[str, ...] = (),
    perfil: dict[str, Any] | None = None,
    no_campus: bool = True,
    origem: str = "portaria",
    tempo_caminhada_ru_min: int | None = None,
    dispensados: list[str] | tuple[str, ...] = (),
    calendario_acad: Any = None,
    oferta: Any = None,
) -> dict[str, Any]:
    """Gera no máximo um cartão contextual determinístico com fonte oficial citada (#65)."""
    d = data_referencia or date.today()
    d_iso = d.isoformat()
    minuto_atual = _parse_hora_min(hora)
    hora_fmt = f"{minuto_atual // 60:02d}:{minuto_atual % 60:02d}"
    trilha_norm = _normalizar_trilha(trilha)
    evitar_set = {_norm(a) for a in alergenicos_evitar if str(a).strip()}
    dispensados_set = {str(x).strip() for x in dispensados if str(x).strip()}
    perfil_limpo = privacidade.sanitizar_perfil_contexto(perfil)

    def _resposta(cartao: dict[str, Any] | None, motivo: str | None = None) -> dict[str, Any]:
        return {
            "data": d_iso,
            "hora": hora_fmt,
            "cartao": cartao,
            "motivo_sem_cartao": motivo if cartao is None else None,
            "persistido_em_servidor": False,
            "enviado_llm_externo": False,
        }

    def _aceito(chave_dispensa: str) -> bool:
        return chave_dispensa not in dispensados_set

    cal_ref = calendario_acad
    if cal_ref is None:
        try:
            cal_ref = calendario.carregar_calendario()
        except Exception:
            cal_ref = None

    info_cal = cal_ref.consultar_data(d) if cal_ref is not None else None

    # Regra 1: Feriado ou fora do período de aulas (calendário oficial #57)
    if info_cal and info_cal.get("status") == "feriado" and info_cal.get("fontes"):
        chave = f"feriado:{d_iso}"
        if _aceito(chave):
            feriado = info_cal.get("feriado") or {}
            nome_f = feriado.get("nome") or "Feriado acadêmico"
            return _resposta({
                "tipo": "feriado",
                "chave_dispensa": chave,
                "dispensavel": True,
                "prioridade": "alta",
                "titulo": f"Feriado hoje: {nome_f}",
                "mensagem": (
                    f"Hoje ({info_cal['data_br']}) não há aula nem expediente acadêmico ({nome_f}). [1] "
                    "Confirme se o RU Gama tem funcionamento especial."
                ),
                "acao_sugerida": {"rotulo": "Ver calendário", "rota": "/calendario"},
                "fontes": _dedup_fontes(info_cal["fontes"]),
            })

    if info_cal and info_cal.get("status") == "fora_periodo_aulas" and info_cal.get("fontes"):
        chave = f"recesso:{d_iso}"
        if _aceito(chave):
            return _resposta({
                "tipo": "fora_periodo_aulas",
                "chave_dispensa": chave,
                "dispensavel": True,
                "prioridade": "media",
                "titulo": "Fora do período letivo regular",
                "mensagem": f"{info_cal['resumo']} [1]",
                "acao_sugerida": {"rotulo": "Ver calendário", "rota": "/calendario"},
                "fontes": _dedup_fontes(info_cal["fontes"]),
            })

    dia_semana = DIAS_SEMANA[d.weekday()]
    eh_dia_util = d.weekday() < 5

    # Regra 2: Primeira/próxima aula do perfil pela manhã ou antes do início (com café/horário)
    if perfil_limpo and d.weekday() < 6:
        aulas_dia, _, usou_sigaa, oferta_ref = minha_semana.coletar_aulas_dia(
            perfil_limpo, dia_semana, oferta=oferta
        )
        proximas = [a for a in aulas_dia if a.get("inicio_min") is not None and a["inicio_min"] > minuto_atual]
        if proximas:
            prox = proximas[0]
            faltam = int(prox["inicio_min"]) - minuto_atual
            if 0 < faltam <= 180:
                chave = f"proxima_aula:{prox.get('codigo') or 'aula'}:{d_iso}"
                if _aceito(chave):
                    ini_txt = f"{prox['inicio_min'] // 60:02d}:{prox['inicio_min'] % 60:02d}"
                    disc = prox.get("disciplina") or prox.get("codigo") or "Próxima aula"
                    sala = prox.get("sala") or "sala a confirmar"
                    extras_ru = ""
                    fontes_aula: list[dict[str, Any]] = []
                    if usou_sigaa and oferta_ref is not None:
                        fontes_aula.append(oferta_ref.fonte_dict())
                    if eh_dia_util and 6 * 60 + 30 <= minuto_atual <= 9 * 60 + 15:
                        extras_ru = " Café da manhã no RU Gama até 09h30. [1]"
                        fontes_aula.insert(0, FONTE_HORARIOS_RU)
                    if not fontes_aula and info_cal and info_cal.get("fontes"):
                        fontes_aula.extend(info_cal["fontes"])
                    if fontes_aula:
                        return _resposta({
                            "tipo": "proxima_aula",
                            "chave_dispensa": chave,
                            "dispensavel": True,
                            "prioridade": "alta",
                            "titulo": f"Próxima aula às {ini_txt}",
                            "mensagem": (
                                f"{disc} às {ini_txt} ({sala}, em {faltam} min; origem de referência: {origem})."
                                f"{extras_ru}"
                            ),
                            "acao_sugerida": {"rotulo": "Abrir Minha Semana", "rota": "/semana"},
                            "fontes": _dedup_fontes(fontes_aula),
                        })

    # Regra 3: Cartão de refeição do RU Gama (dias úteis, dentro ou até 40 min antes da abertura)
    if eh_dia_util and no_campus:
        for ref_id, ini_min, fim_min, rotulo_ref, faixa_txt in _REFEICOES_RU_UTEIS:
            if not (ini_min - 40 <= minuto_atual <= fim_min - 10):
                continue
            chave = f"ru_{ref_id}:{d_iso}"
            if not _aceito(chave):
                continue
            res_card = ferramentas.cardapio_do_dia(
                data=d_iso, refeicao=ref_id, atualizar_se_ausente=False
            )
            prato_txt = ""
            aviso_alerg = ""
            fontes_ru: list[dict[str, Any]] = [FONTE_HORARIOS_RU]
            if res_card.sucesso and res_card.dados.get("cardapios"):
                card_ref = res_card.dados["cardapios"][0]
                prato, conflitos = _prato_principal_da_trilha(card_ref, trilha_norm, evitar_set)
                fontes_ru.extend(res_card.fontes)
                if prato:
                    prato_txt = f" Hoje tem {prato} na trilha {_ROTULO_TRILHA[trilha_norm]}."
                if conflitos:
                    aviso_alerg = f" Atenção: contém {', '.join(conflitos)} na ficha do cardápio."
            caminhada_txt = (
                f" Você está a {tempo_caminhada_ru_min} min a pé do RU."
                if tempo_caminhada_ru_min is not None
                else ""
            )
            if minuto_atual < ini_min:
                faltam_ru = ini_min - minuto_atual
                abertura = f"{rotulo_ref} no RU Gama abre em {faltam_ru} min ({faixa_txt})."
            else:
                abertura = f"{rotulo_ref} no RU Gama aberto agora ({faixa_txt})."
            cit_idx = "[1][2]" if len(_dedup_fontes(fontes_ru)) >= 2 else "[1]"
            return _resposta({
                "tipo": f"ru_{ref_id}",
                "chave_dispensa": chave,
                "dispensavel": True,
                "prioridade": "media",
                "titulo": f"{rotulo_ref} no RU Gama",
                "mensagem": f"{abertura}{prato_txt}{aviso_alerg}{caminhada_txt} {cit_idx}".strip(),
                "acao_sugerida": {"rotulo": "Ver cardápio", "rota": "/cardapio"},
                "fontes": _dedup_fontes(fontes_ru),
            })

    # Regra 4: Sexta-feira à tarde (>= 15h) quando o cardápio da próxima semana já foi publicado
    if d.weekday() == 4 and minuto_atual >= 15 * 60:
        prox_segunda = d + timedelta(days=3)
        dados_prox = cardapio.ler_semana_da_data(prox_segunda)
        if dados_prox:
            chave = f"cardapio_proxima_semana:{prox_segunda.isoformat()}"
            if _aceito(chave):
                fonte_prox = dict(dados_prox.get("fonte") or {})
                if fonte_prox.get("doc_id"):
                    sem = dados_prox["semana"]
                    return _resposta({
                        "tipo": "cardapio_proxima_semana",
                        "chave_dispensa": chave,
                        "dispensavel": True,
                        "prioridade": "baixa",
                        "titulo": "Cardápio da próxima semana publicado",
                        "mensagem": (
                            f"O cardápio do RU Gama para {sem['inicio']} a {sem['fim']} já está disponível. [1]"
                        ),
                        "acao_sugerida": {"rotulo": "Ver próxima semana", "rota": "/cardapio"},
                        "fontes": _dedup_fontes([fonte_prox]),
                    })

    return _resposta(None, motivo="sem_contexto_acionavel")
