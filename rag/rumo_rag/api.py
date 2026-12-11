"""API HTTP do RUmo, no contrato combinado com o Grupo 09 (docs/visao/escopo-grupos.md).

  uvicorn rumo_rag.api:app --port 8002      # dentro de rag/

  GET  /            saudação e status da API multiagente
  GET  /saude       backend de geração, modo de busca, chunks, classificador d1-omni e cardápio
  POST /perguntar   {"pergunta": "...", "contexto": {"campus": "gama", "data": "2026-11-20"}, "max_trechos": 5}
  GET  /grafo       lista os currículos da FCTE ou retorna o grafo completo de um currículo
  POST /grafo/progresso  cálculo stateless de progresso e disciplinas liberadas no grafo
  POST /grafo/plano      sugestão determinística do próximo semestre (o que destrava mais, sem choque)
  GET  /turmas      consulta filtrável à oferta pública de turmas da FCTE (SIGAA #56)
  POST /proativo    cartão contextual determinístico do Milton (Issue #65)
  GET  /precos      tabela de preços por grupo, com fonte (o perfil escolhe o valor no navegador, #66)
  GET  /cardapio    cardápio estruturado da semana atual (#54)
  GET  /privacidade/documento   política e aviso pré-upload para documentos pessoais (#59)
  POST /privacidade/extrair     extração efêmera em RAM de Comprovante de Matrícula SIGAA (#59)
  POST /privacidade/plano-ensino  datas de prova e entrega do plano de ensino, em RAM, por regras
  GET  /web/...     módulo do perfil (rumo-perfil.js) e página de demonstração

O orquestrador do portal (FcteMapping) e o OpenClaw chamam esta rota. A base, o índice e os
prompts dos agentes continuam exclusivos do Grupo 04.
"""
import asyncio
import json
import logging
import os
import re
import secrets
import sys
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone

from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import config, indice, minha_semana, privacidade, proativo, reescrita, telemetria
from .agentes import AgenteFluxo, AgenteRU, Orquestrador, ferramentas, grafo_tool
from .coleta import cardapio
from .coleta import precos as tabela_precos
from .grafo_curricular import _resolver_slug_curso, carregar_repositorio_grafos
from .texto import DIAS_SEMANA as DIAS, normalizar_texto as _norm_txt
from .turmas import carregar_oferta_turmas, normalizar_dia_turma
from .plano_semestre import o_que_te_trava, plano_semestre
from . import plano_ensino

log = logging.getLogger("rumo.api")
log.setLevel(logging.INFO)
if not log.handlers:
    _stdout_handler = logging.StreamHandler(sys.stdout)
    _stdout_handler.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(_stdout_handler)
SEM_BASE = "Não encontrei essa informação nas fontes da base."
AGENTES_ATIVOS = ("Agente RU", "Agente Fluxo", "Agente Validador", "Sintetizador")
# Publicada na internet, a API gastaria a cota do LLM de quem chamasse. Com RUMO_API_TOKEN definido,
# /perguntar exige "Authorization: Bearer <token>" (o mesmo valor em RUMO_API_TOKEN no FcteMapping).
TOKEN = os.getenv("RUMO_API_TOKEN", "").strip()
_CORS_ORIGINS = [
    o.strip() for o in os.getenv("RUMO_CORS_ORIGINS", "*").split(",") if o.strip()
] or ["*"]

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_RATE_LIMIT_PERGUNTAR = int(os.getenv("RUMO_RATE_LIMIT_PERGUNTAR", "30"))
_RATE_LIMIT_PDF = int(os.getenv("RUMO_RATE_LIMIT_PDF", "10"))
_MAX_JSON_BYTES = int(os.getenv("RUMO_MAX_JSON_BYTES", str(256 * 1024)))
_RATE_JANELA_S = 60.0
_RATE_BUCKETS: dict[tuple[str, str], deque[float]] = {}
_ROTAS_NO_STORE = ("/privacidade/", "/minha-semana", "/grafo/progresso", "/grafo/plano", "/proativo")
_ROTAS_PUBLICAS = ("/", "/saude")


def _token_valido(authorization: str | None) -> bool:
    if not TOKEN:
        return True
    esquema, _, valor = (authorization or "").partition(" ")
    return esquema.lower() == "bearer" and secrets.compare_digest(
        valor.strip().encode(), TOKEN.encode()
    )


def _ip_cliente(request: Request) -> str:
    xff = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    if xff and len(xff) <= 64:
        return xff
    return (request.client.host if request.client else "") or "desconhecido"


def _verificar_rate_limit(request: Request, rota: str, limite: int) -> None:
    """Limita rajadas por IP em janela deslizante de 60s (OWASP API4:2023)."""
    if limite <= 0:
        return
    agora = time.monotonic()
    if len(_RATE_BUCKETS) > 2000:
        _RATE_BUCKETS.clear()
    chave = (_ip_cliente(request), rota)
    fila = _RATE_BUCKETS.setdefault(chave, deque())
    corte = agora - _RATE_JANELA_S
    while fila and fila[0] < corte:
        fila.popleft()
    if len(fila) >= limite:
        raise HTTPException(
            429,
            "Limite de requisições excedido. Tente novamente em instantes.",
            headers={"Retry-After": "60"},
        )
    fila.append(agora)


def _aplicar_headers_seguranca(response, path: str, request_id: str) -> None:
    """Anexa cabeçalhos OWASP API8:2023 e Cache-Control no-store em rotas sensíveis."""
    response.headers["X-Request-Id"] = request_id
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
    if any(path.startswith(p) for p in _ROTAS_NO_STORE):
        response.headers["Cache-Control"] = "no-store"


async def _loop_sincronizacao_cardapio() -> None:
    """Mantém o cardápio da semana sincronizado em segundo plano sem bloquear o servidor."""
    while True:
        try:
            await asyncio.to_thread(cardapio.sincronizar_semana_atual)
        except Exception as exc:
            log.warning("Erro inesperado no agendador de cardápio: %s", exc)
        await asyncio.sleep(max(60, config.CARDAPIO_VERIFICAR_INTERVALO_SEGUNDOS))


async def _preaquecer_classificador_d1() -> None:
    """Pré-carrega o classificador LiquidAI/d1-omni-600M sem travar o health check do startup."""
    try:
        await asyncio.to_thread(reescrita._carregar_decisor)
        log.info("Classificador d1-omni pré-carregado: %s", config.MODELO_DECISAO)
    except Exception as exc:
        log.warning("Falha ao pré-carregar classificador d1-omni (%s): %s", type(exc).__name__, exc)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    tarefas: list[asyncio.Task] = []
    if config.CARDAPIO_AUTO_FETCH and not os.getenv("VERCEL"):
        tarefas.append(asyncio.create_task(_loop_sincronizacao_cardapio()))
    if config.USAR_D1 and config.PREAQUECER_D1:
        tarefas.append(asyncio.create_task(_preaquecer_classificador_d1()))
    try:
        yield
    finally:
        for task in tarefas:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


_DOCS_ATIVO = os.getenv("RUMO_DOCS_ATIVO", "1") != "0"

app = FastAPI(
    title="RUmo · Grupo 04",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if _DOCS_ATIVO else None,
    redoc_url="/redoc" if _DOCS_ATIVO else None,
    openapi_url="/openapi.json" if _DOCS_ATIVO else None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-Id"],
    expose_headers=["X-Request-Id"],
)


@app.middleware("http")
async def middleware_log_estruturado(request: Request, call_next):
    """Emite 1 linha JSON por requisição sem PII (RN-05 / Entrega 6)."""
    raw_id = (request.headers.get("X-Request-Id") or "").strip()
    request_id = raw_id if _REQUEST_ID_RE.fullmatch(raw_id) else uuid.uuid4().hex[:12]
    request.state.request_id = request_id
    request.state.log_meta = {}
    inicio = time.monotonic()
    status_code = 500
    erro_tipo: str | None = None
    try:
        if (
            TOKEN
            and request.method != "OPTIONS"
            and request.url.path not in _ROTAS_PUBLICAS
            and not _token_valido(request.headers.get("Authorization"))
        ):
            response = JSONResponse(
                status_code=401,
                content={"detail": "Token ausente ou inválido."},
                headers={"WWW-Authenticate": "Bearer"},
            )
            status_code = 401
            _aplicar_headers_seguranca(response, request.url.path, request_id)
            return response
        if request.method == "POST" and request.url.path not in ("/privacidade/extrair", "/privacidade/plano-ensino"):
            cl = request.headers.get("Content-Length")
            excedeu = bool(cl and cl.isdigit() and int(cl) > _MAX_JSON_BYTES)
            if not excedeu:
                lido = bytearray()
                async for pedaco in request.stream():
                    lido.extend(pedaco)
                    if len(lido) > _MAX_JSON_BYTES:
                        excedeu = True
                        break
                if not excedeu:
                    request._body = bytes(lido)
            if excedeu:
                response = JSONResponse(
                    status_code=413,
                    content={"detail": "Corpo da requisição excede o limite máximo permitido."},
                )
                status_code = 413
                _aplicar_headers_seguranca(response, request.url.path, request_id)
                return response
        response = await call_next(request)
        status_code = response.status_code
        _aplicar_headers_seguranca(response, request.url.path, request_id)
        return response
    except Exception as exc:
        erro_tipo = type(exc).__name__
        raise
    finally:
        meta = getattr(request.state, "log_meta", None) or {}
        evento = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": status_code,
            "latencia_ms": int((time.monotonic() - inicio) * 1000),
            "backend_efetivo": meta.get("backend_efetivo"),
            "degradado": meta.get("degradado"),
            "erro_tipo": erro_tipo,
        }
        log.info(json.dumps(evento, ensure_ascii=False))
WEB = Path(__file__).resolve().parent.parent / "web"
if WEB.is_dir():
    app.mount("/web", StaticFiles(directory=WEB, html=True), name="web")


class Contexto(BaseModel):
    model_config = ConfigDict(extra="ignore")
    campus: str = "gama"
    data: date | None = None
    curso: str | None = Field(default=None, max_length=60)
    perfil: dict | None = None
    curriculo_id: str | None = Field(default=None, max_length=60)
    vigencia: str | None = Field(default=None, max_length=20)
    # Disciplinas já cursadas, estruturadas pela interface (perfil local ou seletor, #110).
    # Só nomes/códigos de disciplina: a API descarta itens com indício de dado pessoal.
    aprovadas: list[str] | None = Field(default=None, max_length=150)


class Pergunta(BaseModel):
    model_config = ConfigDict(extra="ignore")
    pergunta: str = Field(min_length=1, max_length=1000)
    contexto: Contexto = Field(default_factory=Contexto)
    max_trechos: int = Field(default=config.TOP_K, ge=1, le=config.MAX_TRECHOS)
    trace: bool = False
    incluir_trace: bool = False

    @field_validator("pergunta")
    @classmethod
    def validar_pergunta_nao_vazia(cls, v: str) -> str:
        texto = v.strip()
        if not texto:
            raise ValueError("A pergunta não pode conter apenas espaços em branco.")
        return texto


class EntradaMinhaSemana(BaseModel):
    model_config = ConfigDict(extra="ignore")
    perfil: dict = Field(default_factory=dict)
    data: date | None = None
    origem: str = Field(default="portaria", max_length=60)
    margem_seguranca_min: int = Field(default=4, ge=0, le=60)


class EntradaProgressoGrafo(BaseModel):
    model_config = ConfigDict(extra="ignore")
    curriculo_id: str | None = Field(default=None, max_length=60)
    curso: str | None = Field(default=None, max_length=60)
    vigencia: str | None = Field(default=None, max_length=20)
    aprovadas: list[str] = Field(default_factory=list, max_length=150)
    cursando: list[str] = Field(default_factory=list, max_length=40)


class EntradaPlanoGrafo(EntradaProgressoGrafo):
    max_creditos: int = Field(default=24, ge=4, le=40)
    usar_oferta: bool = True


class EntradaProativo(BaseModel):
    model_config = ConfigDict(extra="ignore")
    data: date | None = None
    hora: str | None = Field(default=None, max_length=10)
    trilha: str = Field(default="padrao", max_length=40)
    alergenicos_evitar: list[str] = Field(default_factory=list, max_length=20)
    perfil: dict | None = None
    no_campus: bool = True
    origem: str = Field(default="portaria", max_length=60)
    tempo_caminhada_ru_min: int | None = Field(default=None, ge=0, le=120)
    dispensados: list[str] = Field(default_factory=list, max_length=50)


from .calendario import carregar_calendario, verificar_vigencia_catalogo


def _rotulo_calendario(d: date) -> str:
    """Resume a situação acadêmica da data consultando o calendário estruturado vigente."""
    info = carregar_calendario().consultar_data(d)
    status = info["status"]
    if status == "feriado" and info.get("feriado"):
        return f"feriado: {info['feriado']['nome']}; sem aula/expediente"
    if status == "fora_periodo_aulas":
        return "fora do período de aulas"
    if status == "ponto_facultativo" and info.get("ponto_facultativo"):
        return f"ponto facultativo: {info['ponto_facultativo']['nome']}; confirmar aula"
    if status == "domingo":
        return "domingo; sem aula regular"
    if status == "sem_calendario_vigente":
        return "sem calendário vigente no catálogo"
    return "dia letivo regular"


def com_data(pergunta: str, contexto: Contexto) -> str:
    """'hoje' e 'amanhã' viram a data e a situação no calendário acadêmico vigente."""
    if not contexto.data or not re.search(r"\b(hoje|amanh[ãa])\b", pergunta, re.I):
        return pergunta
    d = contexto.data
    if re.search(r"\bamanh[ãa]\b", pergunta, re.I):
        d = date.fromordinal(d.toordinal() + 1)
    rotulo = _rotulo_calendario(d)
    return f"{pergunta} ({DIAS[d.weekday()]}, {d:%d/%m/%Y} — {rotulo})"


def _criar_orquestrador() -> Orquestrador:
    modo = config.BUSCA if config.BUSCA in ("denso", "bm25", "hibrido") else "bm25"
    if modo in ("hibrido", "denso") and not config.CHROMA.exists():
        log.warning("Índice ChromaDB ausente em %s; usando modo bm25.", config.CHROMA)
        modo = "bm25"
    return Orquestrador(
        agente_ru=AgenteRU(modo=modo),
        agente_fluxo=AgenteFluxo(modo=modo),
    )


def _pagina_int(valor: object) -> int:
    if isinstance(valor, int) and not isinstance(valor, bool):
        return valor
    if isinstance(valor, str) and valor.strip().isdigit():
        return int(valor.strip())
    return 1


def _executar_com_fallback(
    orq: Orquestrador,
    pergunta: str,
    max_trechos: int,
    backend: str,
    **extras,
) -> tuple[dict, str]:
    try:
        resultado = orq.executar(pergunta, k=max_trechos, backend=backend, **extras)
        if backend != "extrativo" and any(
            p.get("erro") or (p.get("ferramenta_chamada") or {}).get("llm_falhou")
            for p in resultado.get("partes", [])
        ):
            raise RuntimeError("Falha de geração em parte multiagente")
        return resultado, backend
    except Exception as exc:
        if backend == "extrativo":
            raise
        log.warning(
            "Execução multiagente com %s falhou (%s); usando o modo extrativo.",
            backend,
            type(exc).__name__,
        )
        resultado = orq.executar(pergunta, k=max_trechos, backend="extrativo", **extras)
        return resultado, "extrativo"


@app.get("/")
def raiz():
    return {
        "servico": "RUmo · Grupo 04",
        "status": "ok",
        "multiagente": True,
        "rotas": [
            "/saude",
            "/perguntar",
            "/grafo",
            "/grafo/progresso",
            "/grafo/plano",
            "/turmas",
            "/proativo",
            "/calendario",
            "/precos",
            "/cardapio",
            "/cardapio/atualizar",
            "/privacidade/documento",
            "/privacidade/extrair",
            "/privacidade/plano-ensino",
            "/minha-semana",
            "/web",
        ],
    }


@app.get("/privacidade/documento")
def obter_politica_privacidade_documento():
    """Contrato oficial de privacidade e aviso pré-upload para documentos pessoais (#59)."""
    return privacidade.politica_privacidade_documento()


@app.get("/calendario")
def consultar_calendario(data: date | None = None):
    """Consulta determinística do calendário acadêmico e vigência no catálogo (Issue #57)."""
    cal = carregar_calendario()
    if data is not None:
        return cal.consultar_data(data)
    return {
        "versao": cal.dados["versao"],
        "semestres": cal.semestres,
        "documentos_calendario": cal.documentos_calendario,
        "vigencia_referencia": verificar_vigencia_catalogo(date.today(), cal.documentos_calendario),
    }


@app.get("/saude")
def saude():
    chunks, _ = indice._bm25()
    dados_semana, _ = cardapio.carregar_semana_atual()
    return {
        "status": "ok",
        "grupo": "grupo04",
        "busca": config.BUSCA,
        "busca_hibrida_disponivel": config.CHROMA.exists(),
        "backend": config.BACKEND,
        "token": bool(TOKEN),
        "modelo": {
            "hf": config.MODELO_HF,
            "ollama": config.MODELO_OLLAMA,
            "openai": config.OPENAI_MODEL,
        }.get(config.BACKEND),
        "classificador": {
            "ativo": bool(config.USAR_D1),
            "modelo": config.MODELO_DECISAO if config.USAR_D1 else None,
            "carregado": bool(reescrita._carregar_decisor.cache_info().currsize),
        },
        "chunks": len(chunks),
        "multiagente": True,
        "agentes": list(AGENTES_ATIVOS),
        "cardapio_semanal": dados_semana is not None,
        "cardapio": cardapio.estado_sincronizacao(),
    }


@app.get("/cardapio")
def obter_cardapio(data: str | None = None, refeicao: str | None = None):
    return ferramentas.cardapio_do_dia(data=data, refeicao=refeicao).para_dict()


@app.post("/cardapio/atualizar")
async def atualizar_cardapio(authorization: str | None = Header(default=None)):
    if not TOKEN:
        raise HTTPException(
            403,
            "Sincronização manual desabilitada sem RUMO_API_TOKEN configurado.",
        )
    exigir_token(authorization)
    dados, info = await asyncio.to_thread(cardapio.sincronizar_semana_atual, forcar=True)
    return {
        "atualizado": dados is not None,
        "status": info.get("status"),
        "semana": dados["semana"] if dados else None,
        "refeicoes_total": len(dados["refeicoes"]) if dados else 0,
        "motivo": info.get("motivo"),
        "estado": cardapio.estado_sincronizacao(),
    }


def exigir_token(authorization: str | None) -> None:
    if not _token_valido(authorization):
        raise HTTPException(401, "Token ausente ou inválido.", headers={"WWW-Authenticate": "Bearer"})


@app.post("/perguntar")
def perguntar(
    entrada: Pergunta,
    request: Request,
    trace: bool = False,
    authorization: str | None = Header(default=None),
):
    # Telemetria opcional (rumo_rag/telemetria.py): um trace por pergunta no MLflow/Databricks,
    # só com MLFLOW_TRACKING_URI. O texto da pergunta só entra com RUMO_TRACE_CONTEUDO=1.
    # Token e limite antes do trace: requisição recusada não vira trace.
    exigir_token(authorization)
    _verificar_rate_limit(request, "/perguntar", _RATE_LIMIT_PERGUNTAR)
    with telemetria.span("perguntar", "CHAIN", entradas={"pergunta": telemetria.texto(entrada.pergunta)}) as sp:
        corpo = _perguntar(entrada, request, trace, authorization)
        sp.saidas({"encontrou_base": corpo.get("encontrou_base"), "fontes": len(corpo.get("fontes") or []),
                   "backend": corpo.get("backend"), "tempo_ms": corpo.get("tempo_ms")})
        telemetria.marcar_trace(
            tags={"backend": corpo.get("backend"), "encontrou_base": corpo.get("encontrou_base"),
                  "origem": request.headers.get("x-rumo-origem") or ("integracao" if authorization else "web")},
            pergunta=entrada.pergunta, resposta=corpo.get("resposta"))
        return corpo


def _perguntar(entrada: Pergunta, request: Request, trace: bool, authorization: str | None):
    inicio = time.monotonic()
    pergunta = com_data(entrada.pergunta.strip(), entrada.contexto)
    if entrada.contexto.curso and entrada.contexto.curso.lower() not in pergunta.lower():
        pergunta += f" (curso: {entrada.contexto.curso})"

    orq = _criar_orquestrador()
    perfil_sanitizado = privacidade.sanitizar_perfil_contexto(entrada.contexto.perfil)
    backend_solicitado = config.BACKEND
    if backend_solicitado == "openai" and privacidade.contem_pii_proibido(entrada.pergunta):
        log.warning("PII detectado no texto da pergunta; bloqueando envio ao LLM externo.")
        backend_solicitado = "extrativo"
    resultado, backend = _executar_com_fallback(
        orq,
        pergunta=pergunta,
        max_trechos=entrada.max_trechos,
        backend=backend_solicitado,
        data=entrada.contexto.data.isoformat() if entrada.contexto.data else None,
        perfil=perfil_sanitizado,
        curso=entrada.contexto.curso,
        curriculo_id=entrada.contexto.curriculo_id,
        vigencia=entrada.contexto.vigencia,
        aprovadas=grafo_tool.sanitizar_aprovadas(entrada.contexto.aprovadas),
    )
    if hasattr(request.state, "log_meta"):
        request.state.log_meta.update({
            "backend_efetivo": backend,
            "degradado": bool(resultado.get("degradado", False)),
        })

    # O contrato v1.0 tem uma lista só de fontes, com `n` único. Com várias partes, o
    # orquestrador entrega a versão renumerada em resposta_contrato/fontes_contrato (#91).
    contrato = "fontes_contrato" in resultado
    fontes_v1 = [
        {
            "n": int(f.get("n") or idx),
            "doc_id": f.get("doc_id") or "",
            "titulo": f.get("titulo") or "",
            "orgao": f.get("orgao") or "",
            "pagina": _pagina_int(f.get("pagina")),
            "coleta": f.get("coleta") or "",
            "url": f.get("url") or "",
        }
        for idx, f in enumerate(resultado.get("fontes_contrato" if contrato else "fontes_citadas", []), start=1)
    ]
    resposta = (resultado.get("resposta_contrato") if contrato else resultado.get("resposta")) or SEM_BASE
    encontrou = bool(fontes_v1) and not resposta.strip().startswith(SEM_BASE)
    corpo = {
        "grupo": "grupo04",
        "resposta": resposta,
        "encontrou_base": encontrou,
        "fontes": fontes_v1,
        "valores_sem_fonte": resultado.get("valores_sem_fonte", []),
        "backend": backend,
        "tempo_ms": int((time.monotonic() - inicio) * 1000),
    }
    if entrada.trace or entrada.incluir_trace or trace:
        corpo["trace"] = {
            "subperguntas": resultado.get("subperguntas", []),
            "etapas": resultado.get("trace", []),
            "interacoes": resultado.get("interacoes", []),
            "degradado": resultado.get("degradado", False),
            "avisos": resultado.get("avisos", []),
        }
    return corpo


@app.get("/precos")
def precos():
    """Tabela de preços do RU por grupo com procedência (perfil escolhe o valor no navegador, #66)."""
    return tabela_precos.carregar()


@app.post("/privacidade/plano-ensino")
async def extrair_datas_plano_ensino(request: Request):
    """Datas de prova e entrega do plano de ensino em PDF, lidas em memória (mesmo regime do #59)."""
    _verificar_rate_limit(request, "/privacidade/plano-ensino", _RATE_LIMIT_PDF)
    buffer = bytearray()
    async for pedaco in request.stream():
        buffer.extend(pedaco)
        if len(buffer) > privacidade.MAX_BYTES_PDF:
            break
    try:
        return plano_ensino.processar_plano_em_memoria(bytes(buffer))
    except ImportError:
        return JSONResponse(status_code=503, content={
            "sucesso": False, "datas": [], "mensagem": "Leitor de PDF indisponível neste servidor.",
            "persistido_em_servidor": False, "enviado_llm_externo": False})
    except ValueError as exc:
        return {"sucesso": False, "datas": [], "mensagem": str(exc),
                "persistido_em_servidor": False, "enviado_llm_externo": False}


@app.post("/privacidade/extrair")
async def extrair_comprovante_matricula(request: Request):
    """Extrai em memória (sem disco nem banco) apenas 4 campos de Comprovante de Matrícula SIGAA (#59)."""
    _verificar_rate_limit(request, "/privacidade/extrair", _RATE_LIMIT_PDF)
    limite = privacidade.MAX_BYTES_PDF
    buffer = bytearray()
    try:
        async for pedaco in request.stream():
            buffer.extend(pedaco)
            if len(buffer) > limite:
                break
        return privacidade.processar_comprovante_em_memoria(bytes(buffer))
    except ImportError:
        return JSONResponse(
            status_code=503,
            content={
                "sucesso": False,
                "recusado": True,
                "motivo": "leitor_pdf_indisponivel",
                "mensagem": "Leitor de PDF indisponível neste servidor; use o processamento no navegador.",
                "tipo_documento": "desconhecido",
                "disciplinas": [],
                "campos_mantidos": list(privacidade.CAMPOS_PERMITIDOS_DOCUMENTO),
                "persistido_em_servidor": False,
                "enviado_llm_externo": False,
            },
        )
    except ValueError as exc:
        return {
            "sucesso": False,
            "recusado": True,
            "motivo": "pdf_invalido",
            "mensagem": str(exc),
            "tipo_documento": "desconhecido",
            "disciplinas": [],
            "campos_mantidos": list(privacidade.CAMPOS_PERMITIDOS_DOCUMENTO),
            "persistido_em_servidor": False,
            "enviado_llm_externo": False,
        }
    finally:
        buffer.clear()


@app.post("/minha-semana")
def obter_minha_semana(entrada: EntradaMinhaSemana):
    """Monta a grade semanal e alertas proativos sem persistir nem enviar o perfil a LLM externo (#59)."""
    perfil_limpo = privacidade.sanitizar_perfil_contexto(entrada.perfil)
    cal = carregar_calendario() if entrada.data is not None else None
    try:
        oferta = carregar_oferta_turmas()
    except FileNotFoundError:
        oferta = None
    semana = minha_semana.montar_semana(
        perfil_limpo,
        data_referencia=entrada.data,
        oferta=oferta,
        calendario_acad=cal,
        origem_deslocamento=entrada.origem,
        margem_seguranca_min=entrada.margem_seguranca_min,
    )
    # Regras do RU na semana: janelas x cardápio oficial (F56) x alergênicos que o perfil evita.
    cardapio_semana, _ = cardapio.carregar_semana_atual(hoje=entrada.data) if entrada.data else (None, None)
    evitar = [str(a)[:30] for a in (entrada.perfil.get("alergenicos_evitar") or [])][:20] if isinstance(entrada.perfil, dict) else []
    semana["regras_ru"] = minha_semana.regras_ru_semana(semana.get("dias") or [], cardapio_semana, evitar)
    return semana


def _selecionar_grafo_api(
    curriculo_id: str | None,
    curso: str | None,
    vigencia: str | None,
):
    repo = carregar_repositorio_grafos()
    if curriculo_id:
        try:
            return repo, repo.por_id(curriculo_id)
        except KeyError as exc:
            raise HTTPException(404, f"Currículo não encontrado: {curriculo_id!r}.") from exc
    if curso:
        slug = _resolver_slug_curso(curso)
        if not slug:
            raise HTTPException(404, f"Nenhum currículo encontrado para o curso {curso!r}.")
        candidatos = repo.selecionar("", curso=slug, vigencia=vigencia)
        if not candidatos:
            raise HTTPException(404, f"Nenhum currículo encontrado para o curso {curso!r}.")
        return repo, candidatos[0]
    return repo, repo.por_id("software-2024-2")


@app.get("/grafo")
def obter_grafo(
    curriculo_id: str | None = None,
    curso: str | None = None,
    vigencia: str | None = None,
):
    """Lista os currículos da FCTE ou devolve o grafo estruturado completo de um currículo."""
    repo = carregar_repositorio_grafos()
    if not curriculo_id and not curso:
        curriculos = repo.listar_curriculos()
        return {
            "versao_schema": "2.0",
            "total_curriculos": len(curriculos),
            "curriculos": curriculos,
        }
    _, grafo = _selecionar_grafo_api(curriculo_id, curso, vigencia)
    dados = grafo.para_dict()
    dados["gargalos"] = [
        {**grafo._no_resumo(d.codigo), "grau_saida": grau}
        for d, grau in grafo.gargalos()
    ]
    dados["caminho_critico"] = [grafo._no_resumo(c) for c in grafo.caminho_critico()]
    dados["outras_vigencias"] = [
        {"curriculo_id": g.curriculo_id, "vigencia": dict(g.vigencia)}
        for g in repo.curriculos.values()
        if g.curso_slug == grafo.curso_slug and g.curriculo_id != grafo.curriculo_id
    ]
    return dados


@app.post("/grafo/progresso")
def calcular_progresso_grafo(entrada: EntradaProgressoGrafo):
    """Calcula progresso e disciplinas liberadas de forma stateless, sem persistência nem LLM."""
    _, grafo = _selecionar_grafo_api(
        entrada.curriculo_id, entrada.curso, entrada.vigencia
    )
    cods_aprov, nao_rec_aprov, amb_aprov = grafo.resolver_itens_aprovadas(entrada.aprovadas)
    cods_curs, nao_rec_curs, amb_curs = grafo.resolver_itens_aprovadas(entrada.cursando)

    set_aprov = set(cods_aprov)
    set_curs = set(cods_curs) - set_aprov

    abertas_conf, abertas_inc = grafo.disciplinas_que_abrem(set_aprov)
    abertas_conf = [c for c in abertas_conf if c not in set_curs]
    abertas_inc = [c for c in abertas_inc if c not in set_curs]

    destrava_cursando: list[str] = []
    if set_curs:
        apos_conf, _ = grafo.disciplinas_que_abrem(set_aprov | set_curs)
        ja_abertas = set(abertas_conf) | set_aprov | set_curs
        destrava_cursando = [c for c in apos_conf if c not in ja_abertas]

    total_discs = len(grafo.disciplinas)
    total_cred_nos = sum(d.creditos for d in grafo.disciplinas.values())
    cred_concluidos = sum(grafo.disciplinas[c].creditos for c in set_aprov if c in grafo.disciplinas)

    ambiguas_out = {
        item: [grafo._no_resumo(d.codigo) for d in cands]
        for item, cands in {**amb_aprov, **amb_curs}.items()
    }
    nao_rec_out = list(dict.fromkeys([*nao_rec_aprov, *nao_rec_curs]))

    return {
        "curriculo_id": grafo.curriculo_id,
        "curso": grafo.curso,
        "vigencia": dict(grafo.vigencia),
        "aprovadas": [grafo._no_resumo(c) for c in sorted(set_aprov)],
        "cursando": [grafo._no_resumo(c) for c in sorted(set_curs)],
        "liberadas_confirmadas": [grafo._no_resumo(c) for c in abertas_conf],
        "liberadas_incertas": [grafo._no_resumo(c) for c in abertas_inc],
        "destrava_com_cursando": [grafo._no_resumo(c) for c in destrava_cursando],
        "resumo": {
            "total_disciplinas_matriz": total_discs,
            "concluidas": len(set_aprov),
            "cursando": len(set_curs),
            "percentual_disciplinas": round((len(set_aprov) / total_discs) * 100, 1) if total_discs else 0.0,
            "creditos_concluidos": cred_concluidos,
            "creditos_matriz": total_cred_nos,
            "percentual_creditos": round((cred_concluidos / total_cred_nos) * 100, 1) if total_cred_nos else 0.0,
        },
        "nao_reconhecidas": nao_rec_out,
        "ambiguas": ambiguas_out,
        # O que mais segura o curso adiante (plano_semestre.py): impacto em cadeia, sem LLM.
        "o_que_te_trava": o_que_te_trava(grafo, set_aprov, set_curs),
        "fonte": grafo._fonte_dict(),
        "persistido_em_servidor": False,
        "enviado_llm_externo": False,
    }


@app.post("/grafo/plano")
def planejar_semestre(entrada: EntradaPlanoGrafo):
    """Sugestão determinística do próximo semestre: liberadas de maior impacto, sem choque de horário."""
    _, grafo = _selecionar_grafo_api(entrada.curriculo_id, entrada.curso, entrada.vigencia)
    cods_aprov, nao_rec_aprov, _ = grafo.resolver_itens_aprovadas(entrada.aprovadas)
    cods_curs, nao_rec_curs, _ = grafo.resolver_itens_aprovadas(entrada.cursando)
    oferta = None
    if entrada.usar_oferta:
        try:
            oferta = carregar_oferta_turmas()
        except FileNotFoundError:
            oferta = None
    plano = plano_semestre(grafo, set(cods_aprov), set(cods_curs) - set(cods_aprov), oferta, entrada.max_creditos)
    return plano | {
        "curriculo_id": grafo.curriculo_id,
        "curso": grafo.curso,
        "nao_reconhecidas": list(dict.fromkeys([*nao_rec_aprov, *nao_rec_curs])),
        "persistido_em_servidor": False,
        "enviado_llm_externo": False,
    }


@app.get("/turmas")
def consultar_turmas(
    codigo: str | None = None,
    dia: str | None = None,
    busca: str | None = None,
    limite: int = Query(default=100, ge=1, le=500),
):
    """Consulta filtrável à oferta pública de turmas da FCTE (SIGAA #56)."""
    try:
        oferta = carregar_oferta_turmas()
    except FileNotFoundError as exc:
        raise HTTPException(503, "Oferta de turmas indisponível no momento.") from exc

    dia_norm = normalizar_dia_turma(dia) if dia else None
    if dia and dia_norm is None:
        raise HTTPException(422, f"Dia inválido: {dia!r}. Use segunda..domingo.")

    if codigo:
        filtradas = oferta.por_codigo(codigo.strip().upper(), dia=dia_norm)
    else:
        filtradas = list(oferta.turmas)
        if dia_norm:
            filtradas = [t for t in filtradas if any(a.get("dia") == dia_norm for a in t.aulas)]

    if busca and busca.strip():
        termo = _norm_txt(busca)
        filtradas = [
            t for t in filtradas
            if termo in _norm_txt(t.codigo)
            or termo in _norm_txt(t.nome)
            or termo in _norm_txt(t.local or "")
            or any(termo in _norm_txt(s) for s in t.salas)
        ]

    pagina = filtradas[:limite]
    return {
        "ano_periodo": oferta.ano_periodo,
        "total_encontradas": len(filtradas),
        "retornadas": len(pagina),
        "turmas": [t.para_dict() for t in pagina],
        "fonte": oferta.fonte_dict(),
    }


@app.post("/proativo")
def obter_cartao_proativo(entrada: EntradaProativo):
    """Cartão contextual determinístico do Milton (Issue #65 — sem LLM, sem persistência)."""
    try:
        oferta = carregar_oferta_turmas()
    except FileNotFoundError:
        oferta = None
    try:
        return proativo.gerar_cartao_proativo(
            data_referencia=entrada.data,
            hora=entrada.hora,
            trilha=entrada.trilha,
            alergenicos_evitar=entrada.alergenicos_evitar,
            perfil=entrada.perfil,
            no_campus=entrada.no_campus,
            origem=entrada.origem,
            tempo_caminhada_ru_min=entrada.tempo_caminhada_ru_min,
            dispensados=entrada.dispensados,
            oferta=oferta,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
