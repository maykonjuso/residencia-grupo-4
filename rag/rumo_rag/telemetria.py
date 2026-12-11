"""Telemetria opcional com MLflow Tracing (traces no Databricks ou num servidor MLflow).

Liga só com MLFLOW_TRACKING_URI definido e o pacote `mlflow-skinny` instalado; senão tudo aqui
vira no-op e a API funciona igual. Cada POST /perguntar vira um trace com spans para a busca,
cada agente, cada ferramenta e cada chamada ao LLM (tokens e custo), seguindo as convenções
GenAI do OpenTelemetry (`gen_ai.*`) e as chaves que a interface do MLflow soma por trace.

Privacidade: o texto das perguntas e respostas só entra no trace com RUMO_TRACE_CONTEUDO=1.
Por padrão fica de fora (só tamanhos, IDs de trechos e métricas). Perfil do estudante nunca entra.

Variáveis:
  MLFLOW_TRACKING_URI          'databricks' (com DATABRICKS_HOST e DATABRICKS_TOKEN) ou URL do MLflow
  RUMO_MLFLOW_EXPERIMENT       nome do experimento (padrão: rumo-rag; no Databricks vira /Shared/rumo-rag)
  RUMO_TRACE_CONTEUDO          1 para gravar o texto das perguntas e respostas
  RUMO_PRECO_ENTRADA_USD_MTOK  preço do LLM por milhão de tokens de entrada (custo no trace)
  RUMO_PRECO_SAIDA_USD_MTOK    preço do LLM por milhão de tokens de saída
"""
from __future__ import annotations

import contextvars
import logging
import os
import threading
from contextlib import contextmanager
from typing import Any, Callable

log = logging.getLogger(__name__)

_mlflow = None
_tentou = False
_trava = threading.Lock()


def nome_experimento(nome: str) -> str:
    """No Databricks o experimento precisa de caminho absoluto: 'rumo-rag' -> '/Shared/rumo-rag'."""
    pasta = os.environ.get("RUMO_MLFLOW_PASTA", "").strip()
    if not pasta and os.environ.get("MLFLOW_TRACKING_URI", "").strip().startswith("databricks"):
        pasta = "/Shared"
    return f"{pasta.rstrip('/')}/{nome}" if pasta and not nome.startswith("/") else nome


def iniciar() -> bool:
    """Liga a telemetria uma vez por processo. Nunca lança: sem MLflow, segue sem traces."""
    global _mlflow, _tentou
    if _mlflow is not None:
        return True
    with _trava:
        if _tentou:
            return _mlflow is not None
        _tentou = True
        if not os.environ.get("MLFLOW_TRACKING_URI", "").strip():
            return False
        try:
            os.environ.setdefault("MLFLOW_ENABLE_ASYNC_TRACE_LOGGING", "true")
            os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
            import mlflow
            mlflow.set_experiment(nome_experimento(os.environ.get("RUMO_MLFLOW_EXPERIMENT", "rumo-rag")))
            _mlflow = mlflow
            log.info("Telemetria MLflow ligada (%s)", nome_experimento(os.environ.get("RUMO_MLFLOW_EXPERIMENT", "rumo-rag")))
        except Exception as erro:   # sem pacote, sem rede ou sem credencial: segue sem traces
            log.warning("Telemetria MLflow desligada: %s", type(erro).__name__)
            _mlflow = None
    return _mlflow is not None


def ativa() -> bool:
    return _mlflow is not None or iniciar()


def conteudo_ativo() -> bool:
    return os.environ.get("RUMO_TRACE_CONTEUDO", "").strip().lower() in ("1", "true", "sim")


def texto(valor: str | None) -> Any:
    """O texto só com RUMO_TRACE_CONTEUDO=1; senão, só o tamanho."""
    if valor is None:
        return None
    return valor if conteudo_ativo() else {"caracteres": len(valor)}


def provedor(url: str) -> str:
    u = (url or "").lower()
    for nome in ("groq", "openrouter", "together", "fireworks", "deepinfra", "mistral", "anthropic", "google"):
        if nome in u:
            return nome
    return "openai"


def uso_tokens(uso: dict | None) -> dict:
    """`usage` do protocolo OpenAI -> atributos GenAI, tokens que o MLflow soma e custo (se houver preço)."""
    if not uso:
        return {"gen_ai.usage.reportado": False}
    entrada = int(uso.get("prompt_tokens") or 0)
    saida = int(uso.get("completion_tokens") or 0)
    total = int(uso.get("total_tokens") or entrada + saida)
    attrs: dict[str, Any] = {
        "gen_ai.usage.reportado": True,
        "gen_ai.usage.input_tokens": entrada,
        "gen_ai.usage.output_tokens": saida,
        "gen_ai.usage.total_tokens": total,
        "mlflow.chat.tokenUsage": {"input_tokens": entrada, "output_tokens": saida, "total_tokens": total},
    }
    # A tabela de preços do MLflow não conhece todos os modelos (ex.: gpt-oss-20b na Groq):
    # com preço configurado, o custo vai explícito e a interface soma por trace.
    try:
        p_in = float(os.environ.get("RUMO_PRECO_ENTRADA_USD_MTOK", ""))
        p_out = float(os.environ.get("RUMO_PRECO_SAIDA_USD_MTOK", ""))
    except ValueError:
        return attrs
    c_in, c_out = entrada * p_in / 1e6, saida * p_out / 1e6
    attrs["mlflow.llm.cost"] = {"input_cost": c_in, "output_cost": c_out, "total_cost": c_in + c_out}
    return attrs


class _Span:
    """Fachada que nunca lança: com span real grava, sem span ignora."""

    def __init__(self, real=None):
        self._real = real

    def atributos(self, dados: dict) -> None:
        if self._real is None:
            return
        try:
            self._real.set_attributes({k: v for k, v in dados.items() if v is not None})
        except Exception:
            pass

    def entradas(self, dados: Any) -> None:
        if self._real is not None:
            try:
                self._real.set_inputs(dados)
            except Exception:
                pass

    def saidas(self, dados: Any) -> None:
        if self._real is not None:
            try:
                self._real.set_outputs(dados)
            except Exception:
                pass


@contextmanager
def span(nome: str, tipo: str = "UNKNOWN", *, atributos: dict | None = None, entradas: Any = None):
    """Span filho do atual (ou raiz de um novo trace). Erros da telemetria nunca chegam à API."""
    if not ativa():
        yield _Span()
        return
    attrs = {k: v for k, v in (atributos or {}).items() if v is not None}
    if attrs.get("gen_ai.request.model") and attrs.get("gen_ai.system"):
        attrs.setdefault("mlflow.llm.model", attrs["gen_ai.request.model"])
        attrs.setdefault("mlflow.llm.provider", attrs["gen_ai.system"])
    try:
        gerenciador = _mlflow.start_span(name=nome, span_type=tipo, attributes=attrs)
        real = gerenciador.__enter__()
    except Exception as erro:
        log.debug("Telemetria: span %s não abriu (%s)", nome, type(erro).__name__)
        yield _Span()
        return
    fachada = _Span(real)
    if entradas is not None:
        fachada.entradas(entradas)
    try:
        yield fachada
    except BaseException as erro:
        try:
            gerenciador.__exit__(type(erro), erro, erro.__traceback__)
        except Exception:
            pass
        raise
    else:
        try:
            gerenciador.__exit__(None, None, None)
        except Exception:
            pass


def marcar_trace(tags: dict | None = None, pergunta: str | None = None, resposta: str | None = None) -> None:
    """Tags do trace atual (origem, backend, degradado...) e prévias só com conteúdo ligado."""
    if not ativa():
        return
    try:
        _mlflow.update_current_trace(
            tags={k: str(v) for k, v in (tags or {}).items() if v is not None},
            request_preview=pergunta[:300] if pergunta and conteudo_ativo() else None,
            response_preview=resposta[:300] if resposta and conteudo_ativo() else None,
        )
    except Exception:
        pass


def no_contexto(funcao: Callable) -> Callable:
    """Para ThreadPoolExecutor.submit: leva o span atual para a thread (senão cada agente vira um trace solto).
    Cada chamada copia o contexto: um Context não pode rodar em duas threads ao mesmo tempo."""
    return _ContextoCopiado(funcao)


class _ContextoCopiado:
    def __init__(self, funcao: Callable):
        self._ctx = contextvars.copy_context()
        self._funcao = funcao

    def __call__(self, *args, **kwargs):
        return self._ctx.run(self._funcao, *args, **kwargs)
