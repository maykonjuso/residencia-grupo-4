"""Camada de ferramentas estruturadas dos agentes RUmo (#62).

Cada ferramenta retorna ``ResultadoFerramenta`` contendo dados estruturados
e procedência documental, permitindo ao agente redigir com base factual e
à interface desenhar componentes a partir da mesma fonte de verdade.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path
import re
import time
from typing import Any

from .. import calendario, config, geracao, minha_semana, privacidade
from ..coleta import cardapio
from ..grafo_curricular import carregar_repositorio_grafos
from ..texto import DIAS_SEMANA as _DIAS_SEMANA, normalizar_texto as _norm
from ..turmas import carregar_oferta_turmas

_DIAS_CURTOS = {
    "segunda": "segunda-feira",
    "segunda-feira": "segunda-feira",
    "terca": "terça-feira",
    "terca-feira": "terça-feira",
    "quarta": "quarta-feira",
    "quarta-feira": "quarta-feira",
    "quinta": "quinta-feira",
    "quinta-feira": "quinta-feira",
    "sexta": "sexta-feira",
    "sexta-feira": "sexta-feira",
    "sabado": "sábado",
    "domingo": "domingo",
}

_MAPA_SEMANA_IDX = {
    "segunda": 0,
    "terca": 1,
    "quarta": 2,
    "quinta": 3,
    "sexta": 4,
    "sabado": 5,
    "domingo": 6,
}

_RESTRICAO_NAO_SUPORTADA = re.compile(
    r"\b(?:calor\w*|kcal|prote[ií]na\w*\s+em\s+gramas?|gramas?\s+de\s+prote[ií]na|"
    r"carboidrat\w*|low[\s-]?carb|cetog[eê]nic\w*|s[oó]dio|hiposs[oó]dic\w*|"
    r"diab[eé]t\w*|hipertens\w*|gordura\w*|macro(?:nutriente)?s?|emagrec\w*|"
    r"dieta\s+especial\w*|sem\s+a[cç][uú]car|zero\s+a[cç][uú]car)\b",
    re.I,
)

_EXCLUSAO_ALERGENICOS = (
    (re.compile(r"\b(?:sem|nao\s+contem|livre\s+de|alergi\w*\s+a)\s+(?:leite|lactose|laticin\w*)\b", re.I), "leite"),
    (re.compile(r"\b(?:sem|nao\s+contem|livre\s+de|alergi\w*\s+a)\s+(?:gluten|trigo)\b|\bceliac\w*\b", re.I), "gluten"),
    (re.compile(r"\b(?:sem|nao\s+contem|livre\s+de|alergi\w*\s+a)\s+soja\b", re.I), "soja"),
    (re.compile(r"\b(?:sem|nao\s+contem|livre\s+de|alergi\w*\s+a)\s+ovos?\b", re.I), "ovo"),
    (re.compile(r"\b(?:sem|nao\s+contem|livre\s+de)\s+(?:suin[oa]|porco)\b", re.I), "suino"),
    (re.compile(r"\b(?:sem|nao\s+contem|livre\s+de|alergi\w*\s+a)\s+amendoim\b", re.I), "amendoim"),
    (re.compile(r"\b(?:sem|nao\s+contem|livre\s+de)\s+pimenta\b", re.I), "pimenta"),
    (re.compile(r"\b(?:sem|nao\s+contem|livre\s+de)\s+cogumelos?\b", re.I), "cogumelo"),
    (re.compile(r"\b(?:sem|nao\s+contem|livre\s+de)\s+mel\b", re.I), "mel"),
    (re.compile(r"\b(?:sem|nao\s+contem|livre\s+de|alergi\w*\s+a)\s+oleaginosas?\b", re.I), "oleaginosa"),
)


@dataclass
class ResultadoFerramenta:
    """Retorno estruturado e com procedência de uma ferramenta de agente."""

    ferramenta: str
    argumentos: dict[str, Any]
    dono: str
    sucesso: bool
    recusado: bool
    motivo_recusa: str | None = None
    dados: dict[str, Any] = field(default_factory=dict)
    fontes: list[dict[str, Any]] = field(default_factory=list)
    trechos_evidencia: list[dict[str, Any]] = field(default_factory=list)
    texto_base: str = ""
    alertas: list[str] = field(default_factory=list)

    def para_trace(self) -> dict[str, Any]:
        return {
            "nome": self.ferramenta,
            "argumentos": dict(self.argumentos),
            "dono": self.dono,
            "sucesso": self.sucesso,
            "recusado": self.recusado,
            "motivo_recusa": self.motivo_recusa,
        }

    def para_dict(self) -> dict[str, Any]:
        return asdict(self)


BACKENDS_LLM = ("ollama", "hf", "openai")


_PADRAO_INCERTEZA_GRAFO = re.compile(r"tracejad|incert", re.I)


def _extrair_codigos_lista(dados: dict[str, Any], chave: str, incluir_alternativas: bool = False) -> list[str]:
    itens = dados.get(chave) or []
    codigos: list[str] = []
    for item in itens:
        if isinstance(item, dict) and item.get("codigo"):
            codigos.append(str(item["codigo"]).upper())
            if incluir_alternativas:
                for alt in item.get("alternativas") or []:
                    if isinstance(alt, dict) and alt.get("codigo"):
                        codigos.append(str(alt["codigo"]).upper())
                    elif isinstance(alt, str) and alt.strip():
                        codigos.append(alt.strip().upper())
    return codigos


def _validar_redacao_grafo(texto_limpo: str, res: ResultadoFerramenta) -> list[str]:
    """Garante que a redação via LLM para `grafo_fluxo` preserve códigos, números e incertezas."""
    violacoes: list[str] = []
    if geracao.valores_sem_fonte(texto_limpo, res.trechos_evidencia):
        violacoes.append("valores_sem_fonte")
    if geracao.resposta_sem_citacao(texto_limpo, res.trechos_evidencia):
        violacoes.append("sem_citacao")

    dados = res.dados or {}
    tipo = dados.get("tipo_consulta")
    texto_norm = _norm(texto_limpo)
    texto_upper = texto_limpo.upper()

    codigos_obrigatorios: list[str] = []
    precisa_incerteza = False
    precisa_sigaa = False

    if tipo == "prerequisitos":
        confirmados = _extrair_codigos_lista(dados, "confirmados", incluir_alternativas=True)
        incertos = _extrair_codigos_lista(dados, "incertos")
        coreqs = _extrair_codigos_lista(dados, "correquisitos")
        codigos_obrigatorios = [*confirmados, *incertos, *coreqs]
        if incertos:
            precisa_incerteza = True
            precisa_sigaa = True
        if not confirmados and re.search(
            r"\bpre-?requisitos?\s+confirmad|\bseta\s+cheia\b",
            texto_norm,
        ) and not re.search(r"\bnao\b|\bnenhum\b", texto_norm):
            violacoes.append("confirmado_inexistente")
    elif tipo == "dependentes":
        conf = _extrair_codigos_lista(dados, "dependentes_confirmados")
        inc = _extrair_codigos_lista(dados, "dependentes_incertos")
        codigos_obrigatorios = [*conf, *inc]
        if inc:
            precisa_incerteza = True
            precisa_sigaa = True
        if (
            not conf
            and not inc
            and re.search(r"\b(?:trava|bloqueia|bloqueiam|impede|impedem)\b", texto_norm)
            and not re.search(r"\bnao\b|\bnenhum|\bsem\s+(?:bloqueio|dependentes)", texto_norm)
        ):
            violacoes.append("bloqueio_inexistente")
    elif tipo == "disciplinas_que_abrem":
        abertas = _extrair_codigos_lista(dados, "abertas_confirmadas")
        incertas = _extrair_codigos_lista(dados, "relacoes_incertas")
        codigos_obrigatorios = [*abertas, *incertas]
        nao_reconhecidas = dados.get("disciplinas_nao_reconhecidas") or []
        ambiguas = dados.get("disciplinas_ambiguas") or {}
        for item in nao_reconhecidas:
            if "nao reconheci" not in texto_norm or _norm(str(item)) not in texto_norm:
                violacoes.append(f"faltou_aviso_nao_reconhecida_{item}")
        if ambiguas and "nao reconheci com seguranca" not in texto_norm:
            violacoes.append("faltou_aviso_disciplina_ambigua")
        for item, candidatas in ambiguas.items():
            if _norm(str(item)) not in texto_norm:
                violacoes.append(f"faltou_item_ambiguo_{item}")
            codigos_obrigatorios.extend(_extrair_codigos_lista({"candidatas": candidatas}, "candidatas"))
        if incertas:
            precisa_incerteza = True
            precisa_sigaa = True
        if not abertas and re.search(
            r"\bseta\s+cheia\b|\bficam?\s+liberad|\blibera\s+[A-Z0-9]",
            texto_norm,
        ) and not re.search(r"\bnao\b|\bnenhum|\bincert|\btracejad", texto_norm):
            violacoes.append("abertura_confirmada_inexistente")
    elif tipo == "gargalo":
        gargalos = dados.get("gargalos") or []
        for g in gargalos:
            if isinstance(g, dict) and g.get("codigo"):
                codigos_obrigatorios.append(str(g["codigo"]).upper())
                codigos_obrigatorios.extend(_extrair_codigos_lista(g, "destinos"))
        grau = dados.get("grau_saida_max")
        if grau is not None and not re.search(rf"\b{re.escape(str(grau))}\b", texto_limpo):
            violacoes.append(f"faltou_grau_{grau}")
    elif tipo == "caminho_critico":
        codigos_obrigatorios = _extrair_codigos_lista(dados, "cadeia")
        precisa_sigaa = True

    for cod in dict.fromkeys(codigos_obrigatorios):
        if cod not in texto_upper:
            violacoes.append(f"faltou_codigo_{cod}")

    if precisa_incerteza and not _PADRAO_INCERTEZA_GRAFO.search(texto_limpo):
        violacoes.append("faltou_termo_incerteza")
    if precisa_sigaa and "sigaa" not in texto_norm:
        violacoes.append("faltou_sigaa")

    return violacoes


FERRAMENTAS_DADOS_PESSOAIS = frozenset({"minha_agenda"})
BACKENDS_LLM_EXTERNOS = frozenset({"openai", "openrouter"})


def redigir_com_ferramenta(
    pergunta: str,
    res: ResultadoFerramenta,
    instrucoes_agente: str,
    backend: str = config.BACKEND,
) -> tuple[str, float, list[str], bool]:
    """Redige resposta natural via LLM sobre a saída estruturada da ferramenta, quando aplicável."""
    alertas = list(res.alertas)
    backend_efetivo = config.BACKEND if backend == "auto" else backend
    if res.ferramenta in FERRAMENTAS_DADOS_PESSOAIS and backend_efetivo in BACKENDS_LLM_EXTERNOS:
        alertas.append(
            "Dados do perfil do estudante não são enviados a LLM externo; resposta determinística preservada."
        )
        return res.texto_base, 0.0, alertas, False
    if res.recusado or not res.trechos_evidencia or backend_efetivo not in BACKENDS_LLM:
        return res.texto_base, 0.0, alertas, False

    extra_grafo = ""
    if res.ferramenta == "grafo_fluxo":
        extra_grafo = (
            "- NUNCA responda com recusa quando houver uma síntese acima.\n"
            "- Preserve TODOS os códigos de disciplinas, quantidades numéricas e opções alternativas (OU) presentes na síntese.\n"
            "- Mantenha a distinção exata entre pré-requisitos confirmados (ou alternativos OU) e ligações "
            "incertas/tracejadas, mantendo 'confirme no SIGAA' quando aplicável.\n"
            "- Se confirmados ou abertas_confirmadas estiver vazio, NUNCA afirme que a disciplina é "
            "pré-requisito confirmado nem que ela está liberada por seta cheia.\n"
            "- Preserve os avisos sobre disciplinas não reconhecidas ou ambíguas; para nomes ambíguos, liste as opções e seus códigos.\n"
        )

    instrucoes_ferr = (
        f"{instrucoes_agente}\n\n"
        f"USO DA FERRAMENTA '{res.ferramenta}':\n"
        "- Você recebeu os dados oficiais recuperados pela ferramenta nos trechos numerados [1], [2], ...\n"
        f"- Síntese exata já calculada pela ferramenta (use como referência obrigatória):\n{res.texto_base}\n\n"
        "Diretrizes de redação:\n"
        "- Redija uma resposta natural, clara e organizada em português com base EXCLUSIVA nesses trechos.\n"
        "- NUNCA invente pratos, ingredientes, alergênicos, calorias, preços, horários, códigos ou disciplinas.\n"
        "- Cite [1] (ou [n] correspondente) ao final de cada afirmação ou item.\n"
        "- Quando precisar listar refeições, opções de prato ou cadeias de disciplinas da ferramenta, "
        "você pode exceder 120 palavras para não omitir itens nem alertas devolvidos pela ferramenta.\n"
        "- Preserve obrigatoriamente qualquer aviso de incerteza ('ligação tracejada' / 'confirme no SIGAA') "
        "e a vigência do currículo.\n"
        f"{extra_grafo}"
    )
    t0 = time.monotonic()
    try:
        texto = geracao.gerar_com_instrucoes(
            pergunta,
            res.trechos_evidencia,
            instrucoes=instrucoes_ferr,
            backend=backend_efetivo,
        )
    except Exception as exc:
        alertas.append(f"Redação via LLM falhou ({type(exc).__name__}); exibindo saída determinística da ferramenta.")
        return res.texto_base, 0.0, alertas, False

    duracao = round(time.monotonic() - t0, 3)
    if not texto or not texto.strip() or geracao.eh_recusa(texto):
        return res.texto_base, duracao, alertas, False

    texto_limpo = texto.strip()
    if "confirme no sigaa" in res.texto_base.lower() and "sigaa" not in texto_limpo.lower():
        texto_limpo += " Confirme no SIGAA. [1]"

    if res.ferramenta == "grafo_fluxo":
        violacoes = _validar_redacao_grafo(texto_limpo, res)
        if violacoes:
            alertas.append(
                f"Redação da LLM omitiu ou contrariou dados do grafo ({', '.join(violacoes)}); "
                "exibindo saída determinística da ferramenta."
            )
            return res.texto_base, duracao, alertas, False

    return texto_limpo, duracao, alertas, True


def _normalizar_data(valor: str | date | None, hoje: date | None = None) -> str:
    ref = hoje or date.today()
    if valor is None:
        return ref.isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    bruto = _norm(str(valor).strip())
    if not bruto or bruto == "hoje":
        return ref.isoformat()
    if bruto == "amanha":
        return (ref + timedelta(days=1)).isoformat()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", bruto):
        date.fromisoformat(bruto)
        return bruto
    if m := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", bruto):
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
    if m := re.fullmatch(r"(\d{1,2})/(\d{1,2})", bruto):
        return date(ref.year, int(m.group(2)), int(m.group(1))).isoformat()
    for chave, alvo_idx in _MAPA_SEMANA_IDX.items():
        if bruto.startswith(chave):
            inicio_semana = ref - timedelta(days=ref.weekday())
            return (inicio_semana + timedelta(days=alvo_idx)).isoformat()
    raise ValueError(f"Data inválida para ferramenta de cardápio: {valor!r}")


def _na_semana_atual(data_iso: str, hoje: date | None = None) -> bool:
    ref = hoje or date.today()
    inicio = ref - timedelta(days=ref.weekday())
    fim = inicio + timedelta(days=6)
    return inicio <= date.fromisoformat(data_iso) <= fim


def _filtrar_refeicoes(dados: dict, data_iso: str, ref_norm: str | None) -> list[dict]:
    return [
        r for r in dados.get("refeicoes", [])
        if r.get("data") == data_iso and (not ref_norm or r.get("refeicao") == ref_norm)
    ]


def _carregar_cardapios(
    data_iso: str,
    ref_norm: str | None,
    atualizar_se_ausente: bool | None = None,
) -> tuple[list[dict], dict | None]:
    """Carrega cardápios exclusivamente do JSON estruturado semanal (nunca da RAG)."""
    caminho_semanal = getattr(config, "CARDAPIO_SEMANAL_JSON", config.DADOS / "cardapio_semanal.json")
    caminho_alvo = caminho_semanal if isinstance(caminho_semanal, Path) else None
    orig_carregar = getattr(cardapio, "_CARREGAR_SEMANA_ATUAL_ORIG", None)
    if orig_carregar is not None and cardapio.carregar_semana_atual is not orig_carregar:
        dados_sem, motivo_sem = cardapio.carregar_semana_atual()
        if not dados_sem:
            return [], {"status": "desatualizado", "motivo": motivo_sem, "semana_local": None}
        encontrados = (
            [r for r in dados_sem.get("refeicoes", []) if not ref_norm or r.get("refeicao") == ref_norm]
            if data_iso == "semana"
            else _filtrar_refeicoes(dados_sem, data_iso, ref_norm)
        )
        return encontrados, {
            "status": "atualizado_cache",
            "semana_local": dados_sem.get("semana"),
            "motivo": None,
            "ultima_semana_publicada": dados_sem.get("semana"),
        }
    dados_local, _ = cardapio.ler_semana_json(caminho_alvo)
    semana_local = dict(dados_local["semana"]) if dados_local else None
    hoje = date.today()

    def _extrair(dados: dict) -> list[dict]:
        if data_iso == "semana":
            return [
                r for r in dados.get("refeicoes", [])
                if not ref_norm or r.get("refeicao") == ref_norm
            ]
        return _filtrar_refeicoes(dados, data_iso, ref_norm)

    if dados_local:
        if data_iso != "semana" or cardapio.semana_contem_data(dados_local, hoje):
            encontrados = _extrair(dados_local)
            if encontrados:
                return encontrados, {
                    "status": "atualizado_cache",
                    "semana_local": semana_local,
                    "motivo": None,
                    "ultima_semana_publicada": semana_local,
                }

    if data_iso != "semana":
        # semana anterior: vem do histórico em dados/cardapios/, nunca da RAG (#98)
        dados_hist = cardapio.ler_semana_historico(date.fromisoformat(data_iso), caminho_alvo)
        if dados_hist:
            encontrados = _extrair(dados_hist)
            if encontrados:
                return encontrados, {
                    "status": "historico",
                    "semana_local": semana_local,
                    "motivo": None,
                    "ultima_semana_publicada": None,
                }

    deve_atualizar = getattr(config, "CARDAPIO_AUTO_FETCH", True) if atualizar_se_ausente is None else atualizar_se_ausente
    info_sync: dict | None = None
    alvo_sync = hoje if data_iso == "semana" else date.fromisoformat(data_iso)
    if deve_atualizar and (data_iso == "semana" or _na_semana_atual(data_iso)):
        dados_novos, info_sync = cardapio.sincronizar_semana_atual(
            referencia=alvo_sync,
            caminho=caminho_alvo,
        )
        if dados_novos:
            encontrados = _extrair(dados_novos)
            if encontrados:
                return encontrados, info_sync

    if not info_sync and semana_local:
        info_sync = {
            "status": "desatualizado_local",
            "semana_local": semana_local,
            "motivo": None,
            "ultima_semana_publicada": None,
        }
    return [], info_sync


def _fontes_e_trechos_cardapio(resultados: list[dict], data_iso: str) -> tuple[list[dict], list[dict], str]:
    fontes: list[dict] = []
    trechos: list[dict] = []
    linhas_texto: list[str] = []

    for idx, r in enumerate(resultados, start=1):
        d_item = r.get("data") or (data_iso if data_iso != "semana" else date.today().isoformat())
        dt = date.fromisoformat(d_item)
        data_br = f"{dt:%d/%m/%Y}"
        dia_nome = _DIAS_SEMANA[dt.weekday()]
        f = dict(r.get("fonte") or {})
        ref_nome = cardapio.REFEICOES.get(r.get("refeicao", ""), r.get("refeicao", ""))
        secao = f"{ref_nome} · {dia_nome} {data_br}"
        fonte = {
            "n": idx,
            "doc_id": f.get("doc_id") or "",
            "titulo": f"Cardápio semanal do RU Gama — {secao}",
            "orgao": "UnB · Diretoria do RU",
            "pagina": f.get("pagina") or 1,
            "secao": secao,
            "url": f.get("url") or "",
            "chunk_id": f.get("chunk_id") or "",
        }
        fontes.append(fonte)

        partes_comp = [f"Cardápio do RU Gama — {secao}:"]
        for comp in r.get("compartimentos", []):
            itens_txt = []
            for o in comp.get("opcoes", []):
                trilha = f" ({o['trilha']})" if o.get("trilha") not in (None, "todas") else ""
                alerg = f" [Alergênicos: {', '.join(o['alergenicos'])}]" if o.get("alergenicos") else ""
                itens_txt.append(f"{o['nome']}{trilha}{alerg}")
            partes_comp.append(f"- {comp['titulo']}: {'; '.join(itens_txt)}")
        if r.get("mesa_apoio"):
            partes_comp.append(f"Mesa de apoio: {', '.join(r['mesa_apoio'])}.")
        evidencia = "\n".join(partes_comp)
        trechos.append({**fonte, "texto": evidencia, "similaridade": 1.0})
        linhas_texto.append(f"{ref_nome} ({dia_nome}, {data_br}) [{idx}]: " + " | ".join(partes_comp[1:]))

    return fontes, trechos, "\n".join(linhas_texto)


def _formatar_intervalo_br(sem: dict | None) -> str | None:
    if not sem or "inicio" not in sem or "fim" not in sem:
        return None
    try:
        ini = date.fromisoformat(sem["inicio"])
        fim = date.fromisoformat(sem["fim"])
        return f"{ini:%d/%m/%Y} a {fim:%d/%m/%Y}"
    except Exception:
        return None


def _motivo_ausencia_cardapio(data_iso: str, ref_norm: str | None, info_sync: dict | None) -> str:
    sufixo_ref = f" ({ref_norm})" if ref_norm else ""
    alvo_txt = "a semana atual" if data_iso == "semana" else data_iso
    if info_sync:
        status = info_sync.get("status")
        origem = info_sync.get("status_origem")
        efetivo = origem if status == "em_cooldown" and origem else status
        intervalo_pub = _formatar_intervalo_br(info_sync.get("ultima_semana_publicada"))
        intervalo_loc = _formatar_intervalo_br(info_sync.get("semana_local"))
        if efetivo == "unb_nao_publicou":
            detalhe = f" Última semana publicada: {intervalo_pub}." if intervalo_pub else ""
            return (
                f"A UnB ainda não publicou o cardápio oficial do RU Gama para {alvo_txt}"
                f"{sufixo_ref}.{detalhe}"
            )
        if efetivo == "erro_coleta":
            motivo = info_sync.get("motivo") or "falha de rede ao consultar o site da UnB"
            return (
                f"Não há cardápio registrado na base para {alvo_txt}{sufixo_ref} e não foi possível "
                f"consultar o site da UnB ({motivo})."
            )
        if intervalo_loc:
            return (
                f"Não há cardápio registrado na base para {alvo_txt}{sufixo_ref} "
                f"(o cardápio local disponível cobre {intervalo_loc})."
            )
    return f"Não há cardápio registrado na base para {alvo_txt}" + (f" ({ref_norm})." if ref_norm else ".")


def cardapio_do_dia(
    data: str | date | None = None,
    refeicao: str | None = None,
    atualizar_se_ausente: bool | None = None,
) -> ResultadoFerramenta:
    """Devolve compartimentos, opções estruturadas e procedência para `data` (ou `'semana'`) e `refeicao`."""
    try:
        if isinstance(data, str) and _norm(data.strip()) in ("semana", "nesta semana", "esta semana"):
            data_iso = "semana"
        else:
            data_iso = _normalizar_data(data)
        ref_norm = cardapio.normalizar_refeicao(refeicao) if refeicao else None
    except ValueError as exc:
        msg = str(exc)
        return ResultadoFerramenta(
            ferramenta="cardapio_do_dia",
            argumentos={"data": str(data), "refeicao": refeicao},
            dono="Agente RU",
            sucesso=False,
            recusado=True,
            motivo_recusa=msg,
            dados={"data": str(data), "refeicao": refeicao, "cardapios": []},
            texto_base=geracao.RECUSA,
            alertas=[msg],
        )

    args = {"data": data_iso, "refeicao": ref_norm}
    resultados, info_sync = _carregar_cardapios(data_iso, ref_norm, atualizar_se_ausente=atualizar_se_ausente)
    if not resultados:
        motivo = _motivo_ausencia_cardapio(data_iso, ref_norm, info_sync)
        dados_recusa: dict[str, Any] = {"data": data_iso, "refeicao": ref_norm, "cardapios": []}
        if info_sync:
            dados_recusa["sincronizacao"] = info_sync
        return ResultadoFerramenta(
            ferramenta="cardapio_do_dia",
            argumentos=args,
            dono="Agente RU",
            sucesso=False,
            recusado=True,
            motivo_recusa=motivo,
            dados=dados_recusa,
            texto_base=geracao.RECUSA,
            alertas=[motivo],
        )

    fontes, trechos, texto_base = _fontes_e_trechos_cardapio(resultados, data_iso)
    dados_ok: dict[str, Any] = {"data": data_iso, "refeicao": ref_norm, "cardapios": resultados}
    if info_sync:
        dados_ok["sincronizacao"] = info_sync
    return ResultadoFerramenta(
        ferramenta="cardapio_do_dia",
        argumentos=args,
        dono="Agente RU",
        sucesso=True,
        recusado=False,
        dados=dados_ok,
        fontes=fontes,
        trechos_evidencia=trechos,
        texto_base=texto_base,
    )


def _interpretar_restricoes(restricoes: list[str] | tuple[str, ...] | None) -> tuple[str | None, set[str], str | None]:
    """Retorna (trilha_preferida, alergenicos_evitar, motivo_nao_suportado)."""
    lista = [str(r).strip() for r in (restricoes or []) if str(r).strip()]
    trilha: str | None = None
    evitar: set[str] = set()
    for item in lista:
        norm = _norm(item)
        if _RESTRICAO_NAO_SUPORTADA.search(norm):
            return (
                None,
                set(),
                (
                    f"Restrição '{item}' exige dados nutricionais ou calóricos que não constam "
                    "nas fontes oficiais do RU."
                ),
            )
        if "vegano" in norm or "vegetariano estrito" in norm:
            trilha = "vegano"
            evitar.update({"leite", "ovo", "mel", "suino"})
        elif "ovolacto" in norm or "vegetariano" in norm:
            trilha = "ovolacto"
            evitar.add("suino")
        elif "padrao" in norm:
            trilha = "padrao"

        for padrao, alerg_id in _EXCLUSAO_ALERGENICOS:
            if padrao.search(norm):
                evitar.add(alerg_id)
        for alerg_id in ("leite", "gluten", "soja", "ovo", "suino", "amendoim", "pimenta", "cogumelo", "mel", "oleaginosa"):
            if norm == f"sem {alerg_id}" or norm == alerg_id:
                evitar.add(alerg_id)
    return trilha, evitar, None


def _justificativa_opcao(opcao: dict, comp_titulo: str, trilha_pedida: str | None, evitar: set[str]) -> str:
    partes: list[str] = [f"{comp_titulo}: {opcao['nome']}"]
    trilha_op = opcao.get("trilha", "todas")
    if trilha_pedida == "vegano":
        if trilha_op == "vegano":
            partes.append("selecionado da trilha vegetariano estrito (vegano)")
        else:
            partes.append("compatível com a trilha vegana (sem ingredientes de origem animal anotados)")
    elif trilha_pedida == "ovolacto":
        if trilha_op in ("ovolacto", "vegano"):
            partes.append(f"compatível com a trilha ovolactovegetariana ({trilha_op})")
        else:
            partes.append("item neutro do compartimento")
    elif trilha_op != "todas":
        partes.append(f"trilha {trilha_op}")
    else:
        partes.append("item disponível no compartimento")

    alergs_op = opcao.get("alergenicos") or []
    if evitar:
        partes.append("sem restrições de " + ", ".join(sorted(evitar)))
    elif alergs_op:
        partes.append("contém alergênicos anotados: " + ", ".join(alergs_op))
    return "; ".join(partes) + "."


def montar_prato(
    data: str | date | None = None,
    refeicao: str = "almoco",
    restricoes: list[str] | tuple[str, ...] | None = None,
    atualizar_se_ausente: bool | None = None,
) -> ResultadoFerramenta:
    """Monta um prato compatível a partir do cardápio estruturado, justificando cada escolha."""
    lista_restr = [str(r).strip() for r in (restricoes or []) if str(r).strip()]
    try:
        data_iso = _normalizar_data(data)
        ref_norm = cardapio.normalizar_refeicao(refeicao or "almoco")
    except ValueError as exc:
        msg = str(exc)
        return ResultadoFerramenta(
            ferramenta="montar_prato",
            argumentos={"data": str(data), "refeicao": refeicao, "restricoes": lista_restr},
            dono="Agente RU",
            sucesso=False,
            recusado=True,
            motivo_recusa=msg,
            dados={"data": str(data), "refeicao": refeicao, "restricoes": lista_restr, "prato": []},
            texto_base=geracao.RECUSA,
            alertas=[msg],
        )

    args = {"data": data_iso, "refeicao": ref_norm, "restricoes": lista_restr}
    trilha_pedida, evitar, motivo_nao_suportado = _interpretar_restricoes(lista_restr)
    if motivo_nao_suportado:
        return ResultadoFerramenta(
            ferramenta="montar_prato",
            argumentos=args,
            dono="Agente RU",
            sucesso=False,
            recusado=True,
            motivo_recusa=motivo_nao_suportado,
            dados={**args, "prato": [], "motivo_recusa": motivo_nao_suportado},
            texto_base=geracao.RECUSA,
            alertas=[motivo_nao_suportado],
        )

    res_card = cardapio_do_dia(data=data_iso, refeicao=ref_norm, atualizar_se_ausente=atualizar_se_ausente)
    if res_card.recusado or not res_card.dados.get("cardapios"):
        dados_recusa = {**args, "prato": []}
        if "sincronizacao" in res_card.dados:
            dados_recusa["sincronizacao"] = res_card.dados["sincronizacao"]
        return ResultadoFerramenta(
            ferramenta="montar_prato",
            argumentos=args,
            dono="Agente RU",
            sucesso=False,
            recusado=True,
            motivo_recusa=res_card.motivo_recusa,
            dados=dados_recusa,
            texto_base=geracao.RECUSA,
            alertas=list(res_card.alertas),
        )

    card_ref = res_card.dados["cardapios"][0]
    alerg_meta = card_ref.get("alergenicos") or {}
    # Se foi pedida exclusão específica de alergênico (não só trilha) e o cardápio não tem anotação, recusa.
    exclusao_explicitamente_pedida = any(
        pad.search(_norm(r)) for r in lista_restr for pad, _ in _EXCLUSAO_ALERGENICOS
    )
    if exclusao_explicitamente_pedida and not alerg_meta.get("disponivel", False):
        motivo = (
            "Não é possível garantir a exclusão de alergênicos porque o cardápio desta data não "
            "possui notações de alergênicos por preparação na fonte."
        )
        return ResultadoFerramenta(
            ferramenta="montar_prato",
            argumentos=args,
            dono="Agente RU",
            sucesso=False,
            recusado=True,
            motivo_recusa=motivo,
            dados={**args, "prato": [], "motivo_recusa": motivo},
            texto_base=geracao.RECUSA,
            alertas=[motivo],
        )

    trilhas_aceitas = {
        "vegano": ("vegano", "todas"),
        "ovolacto": ("ovolacto", "vegano", "todas"),
        "padrao": ("padrao", "todas"),
        None: ("padrao", "ovolacto", "vegano", "todas"),
    }[trilha_pedida]

    escolhas: list[dict[str, Any]] = []
    evidencia_linhas: list[str] = []
    for comp in card_ref.get("compartimentos", []):
        compatíveis: list[dict] = []
        for op in comp.get("opcoes", []):
            if op.get("trilha", "todas") not in trilhas_aceitas:
                continue
            alergs_op = set(op.get("alergenicos") or [])
            if evitar and (alergs_op & evitar):
                continue
            if trilha_pedida == "vegano" and comp["slot"] in ("bebida", "panificacao", "gordura"):
                # Em café da manhã/compartimentos mistos, filtra palavras claramente animais quando não há ícone
                nome_low = _norm(op.get("nome", ""))
                if any(p in nome_low for p in ("manteiga", "queijo", "ricota", "ovo", "frango", "carne")):
                    continue
                if "leite" in nome_low and "soja" not in nome_low and "vegetal" not in nome_low:
                    continue
            compatíveis.append(op)

        if not compatíveis:
            continue

        # Prioriza opção específica da trilha pedida quando existir
        if trilha_pedida:
            compatíveis.sort(key=lambda o: 0 if o.get("trilha") == trilha_pedida else 1)

        selecionadas = compatíveis[: comp.get("max", 1)]
        for op in selecionadas:
            just = _justificativa_opcao(op, comp["titulo"], trilha_pedida, evitar)
            escolhas.append({
                "slot": comp["slot"],
                "titulo": comp["titulo"],
                "opcao_id": op["id"],
                "nome": op["nome"],
                "trilha": op.get("trilha", "todas"),
                "alergenicos": list(op.get("alergenicos") or []),
                "justificativa": just,
                "fonte": dict(op.get("fonte") or card_ref.get("fonte") or {}),
            })
            evidencia_linhas.append(f"- {comp['titulo']}: {op['nome']}")

    if not escolhas:
        motivo = "Nenhuma opção do cardápio atende às restrições informadas."
        return ResultadoFerramenta(
            ferramenta="montar_prato",
            argumentos=args,
            dono="Agente RU",
            sucesso=False,
            recusado=True,
            motivo_recusa=motivo,
            dados={**args, "prato": []},
            texto_base=geracao.RECUSA,
            alertas=[motivo],
        )

    dt = date.fromisoformat(data_iso)
    nome_ref = cardapio.REFEICOES.get(ref_norm, ref_norm)
    dia_nome = _DIAS_SEMANA[dt.weekday()]
    fonte = dict(res_card.fontes[0])
    trecho = {
        **fonte,
        "texto": f"Cardápio do RU Gama — {nome_ref} de {dia_nome}, {dt:%d/%m/%Y}:\n" + "\n".join(evidencia_linhas),
        "similaridade": 1.0,
    }
    cab = f"Prato montado para {nome_ref} de {dia_nome} ({dt:%d/%m/%Y})" + (
        f" · restrições: {', '.join(lista_restr)}" if lista_restr else ""
    )
    linhas_resp = [cab + " [1]:"] + [f"- {e['justificativa']} [1]" for e in escolhas]
    return ResultadoFerramenta(
        ferramenta="montar_prato",
        argumentos=args,
        dono="Agente RU",
        sucesso=True,
        recusado=False,
        dados={
            "data": data_iso,
            "refeicao": ref_norm,
            "restricoes": lista_restr,
            "prato": escolhas,
            "mesa_apoio": list(card_ref.get("mesa_apoio") or []),
        },
        fontes=[fonte],
        trechos_evidencia=[trecho],
        texto_base="\n".join(linhas_resp),
    )


def grafo_fluxo(
    consulta: str,
    curso: str | None = None,
    curriculo_id: str | None = None,
    vigencia: str | None = None,
    aprovadas: list[str] | None = None,
) -> ResultadoFerramenta:
    """Consulta determinística ao grafo curricular multi-curso da FCTE."""
    args: dict[str, Any] = {"consulta": consulta}
    if curso:
        args["curso"] = curso
    if curriculo_id:
        args["curriculo_id"] = curriculo_id
    if vigencia:
        args["vigencia"] = vigencia
    if aprovadas is not None:
        args["aprovadas"] = list(aprovadas)

    res = carregar_repositorio_grafos().consultar_estruturado(
        consulta,
        curso=curso,
        curriculo_id=curriculo_id,
        vigencia=vigencia,
        aprovadas=aprovadas,
    )
    if res is None:
        motivo = "Consulta fora das operações suportadas pelo grafo curricular da FCTE."
        return ResultadoFerramenta(
            ferramenta="grafo_fluxo",
            argumentos=args,
            dono="Agente Fluxo",
            sucesso=False,
            recusado=True,
            motivo_recusa=motivo,
            dados={"fallback_rag": True},
            texto_base=geracao.RECUSA,
            alertas=[motivo],
        )

    fonte = {"n": 1, **res["fonte"]}
    trecho = {**fonte, "texto": res["evidencia"], "similaridade": 1.0}
    return ResultadoFerramenta(
        ferramenta="grafo_fluxo",
        argumentos=args,
        dono="Agente Fluxo",
        sucesso=True,
        recusado=False,
        dados={"tipo_consulta": res["tipo_consulta"], **res["dados"]},
        fontes=[fonte],
        trechos_evidencia=[trecho],
        texto_base=res["texto"],
        alertas=list(res.get("alertas") or []),
    )


def _normalizar_dia_semana(dia: str | None, hoje: date | None = None) -> str:
    ref = hoje or date.today()
    if not dia:
        return _DIAS_SEMANA[ref.weekday()]
    bruto = _norm(dia)
    if bruto == "hoje":
        return _DIAS_SEMANA[ref.weekday()]
    if bruto == "amanha":
        return _DIAS_SEMANA[(ref + timedelta(days=1)).weekday()]
    return _DIAS_CURTOS.get(bruto, dia.strip().lower())


def oferta_turmas(
    consulta: str,
    codigo: str | None = None,
    turma: str | None = None,
    dia: str | None = None,
) -> ResultadoFerramenta:
    """Consulta determinística à oferta pública de turmas da FCTE no SIGAA (#56)."""
    args: dict[str, Any] = {"consulta": consulta}
    if codigo:
        args["codigo"] = codigo
    if turma:
        args["turma"] = turma
    if dia:
        args["dia"] = dia

    try:
        oferta = carregar_oferta_turmas()
    except FileNotFoundError as exc:
        return ResultadoFerramenta(
            ferramenta="oferta_turmas",
            argumentos=args,
            dono="Agente Fluxo",
            sucesso=False,
            recusado=True,
            motivo_recusa=str(exc),
            dados={"fallback_rag": True, "turmas": []},
            texto_base=geracao.RECUSA,
            alertas=[str(exc)],
        )

    itens, meta = oferta.buscar(consulta, codigo=codigo, turma=turma, dia=dia)
    if not itens:
        identificada = bool(meta.get("disciplina_identificada"))
        if identificada:
            motivo = (
                f"Não encontrei turma ofertada na FCTE em {oferta.ano_periodo} (SIGAA público) "
                "para a disciplina/filtros informados."
            )
        else:
            motivo = "Não identifiquei disciplina da FCTE para consultar na oferta de turmas."
        return ResultadoFerramenta(
            ferramenta="oferta_turmas",
            argumentos=args,
            dono="Agente Fluxo",
            sucesso=False,
            recusado=True,
            motivo_recusa=motivo,
            dados={
                "ano_periodo": oferta.ano_periodo,
                "turmas": [],
                "fallback_rag": not identificada,
                **meta,
            },
            texto_base=geracao.RECUSA,
            alertas=[motivo],
        )

    fonte = {"n": 1, **oferta.fonte_dict()}
    coletado_em = oferta.fonte_raw.get("coletado_em", "")
    linhas = [t.formatar_linha(dia=dia) for t in itens]
    obs = (
        f"Dados coletados do SIGAA público em {coletado_em} ({oferta.ano_periodo}); "
        "local e horário podem mudar durante o semestre."
        if coletado_em
        else f"Oferta pública da FCTE ({oferta.ano_periodo}); confirme eventuais alterações no SIGAA."
    )
    trecho = {
        **fonte,
        "texto": (
            f"Oferta de turmas da FCTE — {oferta.ano_periodo}:\n"
            + "\n".join(f"- {l}" for l in linhas)
            + f"\n{obs}"
        ),
        "similaridade": 1.0,
    }
    cab = f"Oferta de turmas da FCTE ({oferta.ano_periodo}) [1]:"
    resp = "\n".join([cab, *(f"- {l} [1]" for l in linhas), f"{obs} [1]"])
    return ResultadoFerramenta(
        ferramenta="oferta_turmas",
        argumentos=args,
        dono="Agente Fluxo",
        sucesso=True,
        recusado=False,
        dados={
            "ano_periodo": oferta.ano_periodo,
            "coletado_em": coletado_em,
            "turmas": [t.para_dict() for t in itens],
            **meta,
        },
        fontes=[fonte],
        trechos_evidencia=[trecho],
        texto_base=resp,
    )


def _nome_disciplina_local(codigo: str) -> str:
    """Resolve o nome oficial da disciplina localmente a partir do grafo curricular."""
    cod = str(codigo or "").strip().upper()
    if not cod:
        return ""
    try:
        repo = carregar_repositorio_grafos()
        for grafo in repo.curriculos.values():
            disc = grafo.disciplinas.get(cod)
            if disc is not None and disc.nome:
                return disc.nome
    except Exception:
        pass
    return cod


def minha_agenda(
    dia: str | None = None,
    perfil: dict[str, Any] | None = None,
    data: str | date | None = None,
) -> ResultadoFerramenta:
    """Retorna as aulas do dia com horário, sala e alertas AI-first a partir do perfil local e SIGAA."""
    perfil_limpo = privacidade.sanitizar_perfil_contexto(perfil)
    aulas_brutas = (perfil_limpo or {}).get("aulas") or []
    discs_brutas = (perfil_limpo or {}).get("disciplinas") or []
    turmas_brutas = (perfil_limpo or {}).get("turmas") or []
    tem_perfil = bool(aulas_brutas or discs_brutas or turmas_brutas)

    consulta_cal: dict[str, Any] | None = None
    data_iso: str | None = None
    dia_bruto_norm = _norm(str(dia or ""))
    if data is not None and str(data).strip():
        try:
            data_base = data if isinstance(data, date) else date.fromisoformat(_normalizar_data(data))
            data_alvo = data_base
            if dia_bruto_norm and dia_bruto_norm not in ("hoje", "amanha"):
                for chave_d, idx_d in _MAPA_SEMANA_IDX.items():
                    if dia_bruto_norm.startswith(chave_d):
                        inicio_sem = data_base - timedelta(days=data_base.weekday())
                        data_alvo = inicio_sem + timedelta(days=idx_d)
                        break
            data_iso = data_alvo.isoformat()
            consulta_cal = calendario.carregar_calendario().consultar_data(data_alvo)
        except Exception:
            consulta_cal = None

    if consulta_cal is not None and (not dia_bruto_norm or dia_bruto_norm in ("hoje", "amanha")):
        dia_norm = consulta_cal["dia_semana"]
    else:
        dia_norm = _normalizar_dia_semana(dia)

    args: dict[str, Any] = {"dia": dia_norm, "perfil_informado": tem_perfil}
    if data_iso:
        args["data"] = data_iso

    if not tem_perfil:
        motivo = "Não há aulas cadastradas no perfil do estudante para consultar a agenda."
        return ResultadoFerramenta(
            ferramenta="minha_agenda",
            argumentos=args,
            dono="Agente Fluxo",
            sucesso=False,
            recusado=True,
            motivo_recusa=motivo,
            dados={"dia": dia_norm, "data": data_iso, "dia_sem_aula": False, "aulas": []},
            texto_base=geracao.RECUSA,
            alertas=[motivo],
        )

    aulas_dia, avisos, usou_sigaa, oferta_ref = minha_semana.coletar_aulas_dia(
        perfil_limpo, dia_norm
    )
    analise = minha_semana.gerar_insights_dia(
        dia_norm,
        aulas_dia,
        consulta_calendario=consulta_cal,
    )
    insights = analise["insights"]
    bloqueado_cal = analise["bloqueado_por_calendario"]

    dia_cmp = _norm(dia_norm)
    fontes: list[dict[str, Any]] = []
    trechos: list[dict[str, Any]] = []

    def _fmt_aula(a: dict[str, Any]) -> str:
        id_turma = f"{a['codigo']} · Turma {a['turma']}" if a.get("turma") and a["codigo"] else a["codigo"]
        if a["disciplina"] and a["disciplina"] != a["codigo"] and id_turma:
            rotulo = f"{a['disciplina']} ({id_turma})"
        elif id_turma:
            rotulo = id_turma
        else:
            rotulo = a["disciplina"]
        return f"{a['horario']} · {rotulo} — Sala {a['sala'] or 'não informada'}"

    def _adicionar_fonte(meta: dict[str, Any], texto_trecho: str) -> int:
        n = len(fontes) + 1
        entrada = {"n": n, **meta}
        fontes.append(entrada)
        trechos.append({**entrada, "texto": texto_trecho, "similaridade": 1.0})
        return n

    notas_calculadas = [
        ins["mensagem"]
        for ins in insights
        if ins.get("tipo") in ("intervalo_apertado", "janela_ru")
    ]
    sufixo_notas = ("\nObservações calculadas:\n" + "\n".join(f"- {m}" for m in notas_calculadas)) if notas_calculadas else ""

    tem_manual = any(a.get("origem") != "SIGAA" for a in aulas_dia)
    if tem_manual:
        linhas_manual = [_fmt_aula(a) for a in aulas_dia if a.get("origem") != "SIGAA"]
        _adicionar_fonte(
            {
                "doc_id": "PERFIL",
                "titulo": "Agenda informada no perfil local do estudante",
                "orgao": "Perfil local",
                "pagina": 1,
                "secao": dia_norm,
                "url": "",
                "chunk_id": f"PERFIL-{dia_cmp}",
            },
            f"Agenda de {dia_norm}:\n" + "\n".join(f"- {l}" for l in linhas_manual) + sufixo_notas,
        )
        sufixo_notas = ""

    if usou_sigaa and oferta_ref is not None and (
        any(a.get("origem") == "SIGAA" for a in aulas_dia) or not aulas_dia
    ):
        linhas_sigaa = [_fmt_aula(a) for a in aulas_dia if a.get("origem") == "SIGAA"]
        texto_sigaa = (
            (
                f"Agenda de {dia_norm} (hidratada pela oferta {oferta_ref.ano_periodo} do SIGAA):\n"
                + "\n".join(f"- {l}" for l in linhas_sigaa)
            )
            if linhas_sigaa
            else f"Agenda de {dia_norm} (verificada na oferta {oferta_ref.ano_periodo} do SIGAA): nenhuma aula cadastrada (dia sem aula)."
        )
        _adicionar_fonte(oferta_ref.fonte_dict(), texto_sigaa + sufixo_notas)
        sufixo_notas = ""

    if not aulas_dia and not fontes:
        _adicionar_fonte(
            {
                "doc_id": "PERFIL",
                "titulo": "Agenda informada no perfil local do estudante",
                "orgao": "Perfil local",
                "pagina": 1,
                "secao": dia_norm,
                "url": "",
                "chunk_id": f"PERFIL-{dia_cmp}",
            },
            f"Agenda de {dia_norm}: nenhuma aula cadastrada no perfil local (dia sem aula).",
        )

    idx_cal = 1
    if consulta_cal is not None and (consulta_cal.get("fontes") or []):
        f_cal = consulta_cal["fontes"][0]
        idx_cal = _adicionar_fonte(
            {
                "doc_id": f_cal["doc_id"],
                "titulo": f_cal["titulo"],
                "orgao": f_cal["orgao"],
                "pagina": f_cal.get("pagina", 1),
                "secao": f"Calendário {f_cal.get('semestre', '')}".strip(),
                "url": f_cal.get("url", ""),
                "chunk_id": f"calendario-{f_cal['doc_id']}-{data_iso or dia_cmp}",
            },
            consulta_cal.get("resumo") or "",
        )

    idx_ru = 1
    if analise["janelas_ru"] and not bloqueado_cal:
        idx_ru = _adicionar_fonte(
            {
                **minha_semana.FONTE_HORARIOS_RU,
                "chunk_id": f"F03-ru-gama-{dia_cmp}",
            },
            minha_semana.TEXTO_EVIDENCIA_RU_GAMA,
        )

    if bloqueado_cal or not aulas_dia:
        if bloqueado_cal and insights:
            resp = f"{insights[0]['mensagem']} [{idx_cal}]"
        else:
            resp = f"Não há aulas cadastradas para {dia_norm} (dia sem aula). [1]"
        return ResultadoFerramenta(
            ferramenta="minha_agenda",
            argumentos=args,
            dono="Agente Fluxo",
            sucesso=True,
            recusado=False,
            dados={
                "dia": dia_norm,
                "data": data_iso,
                "dia_sem_aula": True,
                "aulas": [],
                "aulas_cadastradas_no_dia": aulas_dia,
                "hidratado_sigaa": usou_sigaa,
                "calendario": consulta_cal,
                "insights": insights,
                "janelas_ru": [],
                "intervalos_apertados": [],
                "saida_recomendada": None,
                "contrato_mapa": dict(minha_semana.CONTRATO_MAPA_GRUPO09),
            },
            fontes=fontes,
            trechos_evidencia=trechos,
            texto_base=resp,
            alertas=avisos,
        )

    idx_por_origem = {
        "PERFIL": next((f["n"] for f in fontes if f["doc_id"] == "PERFIL"), 1),
        "SIGAA": next((f["n"] for f in fontes if f["doc_id"] == "F59"), 1),
    }
    linhas_resp = [
        f"- {_fmt_aula(a)} [{idx_por_origem.get(a.get('origem', 'PERFIL'), 1)}]"
        for a in aulas_dia
    ]
    alertas_linhas: list[str] = []
    for ins in insights:
        tipo_ins = ins.get("tipo")
        if tipo_ins == "janela_ru":
            alertas_linhas.append(f"- {ins['mensagem']} [{idx_ru}]")
        elif tipo_ins == "ponto_facultativo":
            alertas_linhas.append(f"- {ins['mensagem']} [{idx_cal}]")
        elif tipo_ins == "intervalo_apertado":
            alertas_linhas.append(f"- {ins['mensagem']} [1]")

    resp = f"Suas aulas em {dia_norm} [1]:\n" + "\n".join(linhas_resp)
    if alertas_linhas:
        resp += "\n\nAlertas e observações:\n" + "\n".join(alertas_linhas)
    return ResultadoFerramenta(
        ferramenta="minha_agenda",
        argumentos=args,
        dono="Agente Fluxo",
        sucesso=True,
        recusado=False,
        dados={
            "dia": dia_norm,
            "data": data_iso,
            "dia_sem_aula": False,
            "aulas": aulas_dia,
            "hidratado_sigaa": usou_sigaa,
            "calendario": consulta_cal,
            "insights": insights,
            "janelas_ru": analise["janelas_ru"],
            "intervalos_apertados": analise["intervalos_apertados"],
            "saida_recomendada": analise["saida_recomendada"],
            "contrato_mapa": dict(minha_semana.CONTRATO_MAPA_GRUPO09),
        },
        fontes=fontes,
        trechos_evidencia=trechos,
        texto_base=resp,
        alertas=avisos,
    )


def _extrair_data_arg(pergunta: str, contexto: dict[str, Any]) -> str | None:
    q = _norm(pergunta)
    if contexto.get("data"):
        raw = str(contexto["data"]).strip()
        if re.search(r"\bamanha\b", q):
            try:
                return (date.fromisoformat(raw) + timedelta(days=1)).isoformat()
            except ValueError:
                pass
        return raw
    if m := re.search(r"\b(\d{4}-\d{2}-\d{2})\b", q):
        return m.group(1)
    if m := re.search(r"\b(\d{1,2}/\d{1,2}(?:/\d{4})?)\b", q):
        return m.group(1)
    if re.search(r"\bamanha\b", q):
        return "amanha"
    for chave in ("segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo"):
        if re.search(rf"\b{chave}(?:-feira)?\b", q):
            return chave
    return None


def _extrair_refeicao_arg(pergunta: str) -> str:
    q = _norm(pergunta)
    if re.search(r"\b(?:cafe(?:\s+da\s+manha)?|desjejum)\b", q):
        return "cafe"
    if re.search(r"\b(?:jantar|janta)\b", q):
        return "jantar"
    return "almoco"


def _extrair_restricoes_arg(pergunta: str) -> list[str]:
    restricoes: list[str] = []
    q = _norm(pergunta)
    if re.search(r"\bvegan[oa]\b|\bvegetariano\s+estrito\b", q):
        restricoes.append("vegano")
    elif re.search(r"\bovolactovegetariano\b|\bvegetarian[oa]\b", q):
        restricoes.append("ovolacto")

    if m := re.search(r"(?:menos\s+de|at[eé]|abaixo\s+de|m[aá]ximo\s+de)?\s*\d+\s*(?:k?cal|calorias?)\b|\bcal[oó]ric\w*\b|\bcalorias?\b", pergunta, re.I):
        restricoes.append(m.group(0).strip())
    for pad, nome_alerg in _EXCLUSAO_ALERGENICOS:
        if pad.search(q):
            restricoes.append(f"sem {nome_alerg}")
    if _RESTRICAO_NAO_SUPORTADA.search(q) and not any(_RESTRICAO_NAO_SUPORTADA.search(_norm(r)) for r in restricoes):
        if m := _RESTRICAO_NAO_SUPORTADA.search(pergunta):
            restricoes.append(m.group(0).strip())
    return restricoes


_PERGUNTA_NORMA_RU = re.compile(
    r"\b(?:prec[oó]s?|valores?|valor|custa\w*|tarifas?|pagar?|pagam|paga|isenc[aã]o|isent[oa]s?"
    r"|gratuit[oa]s?|grupo\s*(?:[1-4]|i{1,3}v?)|aux[ií]lio|pnaes|edital|resolu[cç][aã]o"
    r"|regimento|hor[aá]rios?|que\s+horas|abre|fecha|funciona\w*|carteirinha|catraca"
    r"|cr[eé]ditos?|recarreg\w*|como\s+acessar|como\s+funciona|quais\s+s[aã]o\s+os\s+\d+\s+alerg[eê]nicos)\b",
    re.I,
)

_PERGUNTA_CARDAPIO = re.compile(
    r"\b(?:cardapio\w*|menu"
    r"|o\s+que\s+(?:tem|ha|vai\s+ter|sera\s+servid[oa]|servem)"
    r"|qual\s+(?:e\s+)?(?:o\s+prato|a\s+sobremesa|a\s+salada|a\s+guarnicao|a\s+bebida|o\s+refresco|o\s+almoco|o\s+jantar|o\s+cafe)"
    r"|prato\s+principal|sobremesa|guarnicao|salada|refresco|sopa|mesa\s+de\s+apoio"
    r"|opca[oõ]\w*\s+(?:vegan\w*|vegetarian\w*|ovolacto\w*)"
    r"|almoco|jantar|janta|cafe\s+da\s+manha|desjejum)\b",
    re.I,
)


def extrair_chamada_ru(pergunta: str, contexto: dict[str, Any] | None = None) -> tuple[str, dict[str, Any]] | None:
    """Seleciona a ferramenta do Agente RU: qualquer pergunta de cardápio usa ferramenta, nunca RAG."""
    ctx = contexto or {}
    ferr_forcada = ctx.get("ferramenta")
    q = _norm(pergunta)

    if ferr_forcada == "montar_prato" or re.search(
        r"\b(?:mont[aeo]\w*|sugir\w*|escolh\w*|combin\w*)\s+(?:um\s+|o\s+|meu\s+)?(?:prato|bandeja|almoco|jantar|cafe)\b"
        r"|\bmontagem\s+de\s+prato\b"
        r"|\bprato\s+(?:vegan\w*|vegetarian\w*|ovolacto\w*|sem\s+\w+|com\s+menos\s+de)\b",
        q,
    ):
        return (
            "montar_prato",
            {
                "data": _extrair_data_arg(pergunta, ctx),
                "refeicao": _extrair_refeicao_arg(pergunta),
                "restricoes": _extrair_restricoes_arg(pergunta),
            },
        )

    menciona_cardapio_explicito = bool(re.search(r"\b(?:cardapio\w*|menu)\b", q))
    eh_norma = bool(_PERGUNTA_NORMA_RU.search(q))
    eh_cardapio = bool(_PERGUNTA_CARDAPIO.search(q))
    if ferr_forcada == "cardapio_do_dia" or (
        (menciona_cardapio_explicito and not re.search(r"\bcomo\s+funciona\b", q))
        or (eh_cardapio and not eh_norma)
    ):
        data_arg = _extrair_data_arg(pergunta, ctx)
        if data_arg is None and re.search(r"\b(?:semana|quais\s+dias)\b", q):
            data_arg = "semana"
        return (
            "cardapio_do_dia",
            {
                "data": data_arg,
                "refeicao": _extrair_refeicao_arg(pergunta) if re.search(r"\b(cafe|desjejum|almoco|jantar|janta)\b", q) else None,
            },
        )

    return None


_PERGUNTA_OFERTA_TURMAS = re.compile(
    r"\b(?:que\s+horas\s+(?:e|eh|tem|sera|comeca|acontece)\s*(?:a\s+|as\s+)?aula"
    r"|horarios?\s+(?:de|da|do|das|dos)\b"
    r"|onde\s+(?:e|eh|fica|acontece|sera)\s+(?:a\s+|as\s+)?aula"
    r"|qual\s+(?:e\s+|eh\s+)?(?:a\s+)?sala\s+(?:de|da|do)\b"
    r"|em\s+(?:qual|que)\s+sala\s*(?:e|eh|fica|tem)?\s*(?:a\s+)?aula"
    r"|turmas?\s+(?:ofertadas?\s+)?(?:de|da|do)\b"
    r"|oferta\s+de\s+turmas?"
    r"|turma\s+\d{1,2}\s+(?:de|da|do)\b)\b",
    re.I,
)


def _extrair_dia_semana_explicito(q_norm: str) -> str | None:
    for chave in ("segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo"):
        if re.search(rf"\b{chave}(?:-feira)?\b", q_norm):
            return chave
    return None


def extrair_chamada_fluxo(pergunta: str, contexto: dict[str, Any] | None = None) -> tuple[str, dict[str, Any]] | None:
    """Seleciona a ferramenta do Agente Fluxo quando aplicável."""
    ctx = contexto or {}
    q = _norm(pergunta)
    perfil = ctx.get("perfil")
    tem_perfil = bool(
        isinstance(perfil, dict)
        and (perfil.get("aulas") or perfil.get("turmas") or perfil.get("disciplinas"))
    )

    if ctx.get("ferramenta") == "minha_agenda" or re.search(
        r"\b(?:minha\s+(?:agenda|semana|grade)|minhas?\s+(?:aulas?|materias?|disciplinas?)|agenda\s+de\s+aulas?)\b"
        r"|\b(?:quais|que)\s+(?:aulas?|materias?|disciplinas?)\s+(?:eu\s+)?tenho\b"
        r"|\btenho\s+(?:aula|aulas|materia|materias|disciplina|disciplinas)\b",
        q,
    ) or (tem_perfil and re.search(r"\bqual\s+(?:e\s+)?a\s+sala\s+d[ae]\b", q)):
        dia_arg = "hoje"
        data_arg = str(ctx["data"]) if ctx.get("data") else None
        if re.search(r"\bamanha\b", q):
            dia_arg = "amanha"
            if data_arg:
                try:
                    data_arg = (date.fromisoformat(_normalizar_data(data_arg)) + timedelta(days=1)).isoformat()
                except Exception:
                    pass
        else:
            dia_exp = _extrair_dia_semana_explicito(q)
            if dia_exp:
                dia_arg = dia_exp
        args_agenda: dict[str, Any] = {
            "dia": dia_arg,
            "perfil": privacidade.sanitizar_perfil_contexto(perfil),
        }
        if data_arg:
            args_agenda["data"] = data_arg
        return ("minha_agenda", args_agenda)

    if ctx.get("ferramenta") == "oferta_turmas" or _PERGUNTA_OFERTA_TURMAS.search(q):
        args_turmas: dict[str, Any] = {"consulta": pergunta}
        if ctx.get("codigo"):
            args_turmas["codigo"] = str(ctx["codigo"])
        m_turma = re.search(r"\bturma\s*(\d{1,2})\b|\bt(\d{1,2})\b", q)
        if ctx.get("turma"):
            args_turmas["turma"] = str(ctx["turma"])
        elif m_turma:
            args_turmas["turma"] = m_turma.group(1) or m_turma.group(2)
        dia_exp = ctx.get("dia") or _extrair_dia_semana_explicito(q)
        if dia_exp:
            args_turmas["dia"] = str(dia_exp)
        if ctx.get("ferramenta") == "oferta_turmas":
            return ("oferta_turmas", args_turmas)
        try:
            _, meta_t = carregar_oferta_turmas().buscar(
                pergunta,
                codigo=args_turmas.get("codigo"),
                turma=args_turmas.get("turma"),
                dia=args_turmas.get("dia"),
            )
            if meta_t.get("disciplina_identificada"):
                return ("oferta_turmas", args_turmas)
        except FileNotFoundError:
            pass

    from . import grafo_tool

    curso = ctx.get("curso")
    curriculo_id = ctx.get("curriculo_id")
    vigencia = ctx.get("vigencia")
    # Origem da lista de aprovadas (#110): a interface manda estruturada (perfil local / seletor);
    # senão o LLM extrai pelo schema de `grafo_fluxo`; senão o grafo usa o regex mask-first.
    aprovadas = grafo_tool.sanitizar_aprovadas(ctx.get("aprovadas"))
    extracao = "contexto" if aprovadas is not None else "texto"
    consulta = pergunta
    args_llm = None
    if aprovadas is None:
        args_llm = grafo_tool.extrair_argumentos_llm(pergunta, ctx.get("backend", ""))
        if args_llm is not None:
            if args_llm.get("aprovadas"):
                aprovadas = args_llm["aprovadas"]
                extracao = "llm"
            curso = curso or args_llm.get("curso")
            curriculo_id = curriculo_id or args_llm.get("curriculo_id")
            vigencia = vigencia or args_llm.get("vigencia")
    repo = carregar_repositorio_grafos()
    res_grafo = repo.consultar_estruturado(
        consulta,
        curso=curso,
        curriculo_id=curriculo_id,
        vigencia=vigencia,
        aprovadas=aprovadas,
    )
    if res_grafo is None and args_llm is not None:
        # A pergunta escapou das regras textuais, mas o LLM reconheceu a operação: tenta a forma canônica.
        canonica = grafo_tool.consulta_canonica(args_llm)
        res_canonica = repo.consultar_estruturado(
            canonica, curso=curso, curriculo_id=curriculo_id, vigencia=vigencia, aprovadas=aprovadas,
        ) if canonica else None
        if res_canonica is not None:
            consulta, res_grafo, extracao = canonica, res_canonica, "llm"
    if res_grafo is not None:
        args_grafo: dict[str, Any] = {"consulta": consulta}
        if curso:
            args_grafo["curso"] = curso
        if curriculo_id:
            args_grafo["curriculo_id"] = curriculo_id
        if vigencia:
            args_grafo["vigencia"] = vigencia
        if aprovadas is not None:
            args_grafo["aprovadas"] = list(aprovadas)
        ctx["extracao_aprovadas"] = extracao
        return ("grafo_fluxo", args_grafo)

    return None
