"""Geração da resposta fundamentada nos chunks recuperados, com citação das fontes.

Este módulo garante duas regras de negócio (docs/entrega-1/regras-de-negocio.md):

- RN-02 · toda afirmação cita documento, página e URL: a regra 2 do prompt exige [n] depois
  de cada afirmação; `citacoes_usadas` resolve cada [n] em documento, página e URL; e
  `resposta_sem_citacao` acusa a resposta que não cita nada.
- RN-03 · fora da base, recusa: a regra 3 do prompt e o atalho de `gerar` sem trechos usam a
  mesma frase, `RECUSA`; `valores_sem_fonte` alerta quando aparece valor que não está nos trechos.
"""
import json
import re
import urllib.request
from functools import lru_cache

from . import config, telemetria

# RN-03: a frase de recusa é uma só no sistema inteiro. Mudar aqui muda o prompt e o código.
RECUSA = "Não encontrei essa informação nas fontes da base."

# Regras 2 (RN-02) e 3 (RN-03) do prompt. Mexeu no texto? Rode a avaliação (CLAUDE.md).
INSTRUCOES = f"""Você é o RUmo, assistente dos estudantes da FCTE/UnB (campus Gama) para dúvidas sobre o \
Restaurante Universitário e sobre o fluxo de disciplinas dos cursos.
Regras:
1. Responda em português, de forma direta, usando SOMENTE as informações dos trechos numerados abaixo.
2. Depois de cada afirmação, cite o trecho usado entre colchetes, por exemplo [1] ou [2][3].
3. Se os trechos não trazem a resposta, diga exatamente: "{RECUSA}" \
e sugira o órgão responsável. Não invente valores, datas, códigos ou pré-requisitos.
4. Se a informação depende do perfil do estudante (grupo de pagamento, curso, ano de ingresso), diga isso.
5. Seja conciso: no máximo 120 palavras. Copie valores, datas, códigos e nomes exatamente como estão nos trechos."""

PROMPT_SEM_RAG = (
    "Você é um assistente acadêmico da Universidade de Brasília (UnB - campus Gama/FCTE). "
    "Responda à pergunta do estudante com base no seu conhecimento prévio de forma direta e concisa (máximo 120 palavras)."
)


def montar_contexto(trechos: list[dict]) -> str:
    partes = []
    for i, t in enumerate(trechos, start=1):
        secao = f" · seção: {t['secao']}" if t.get("secao") else ""
        partes.append(f"[{i}] Fonte {t['doc_id']} — {t['titulo']} ({t['orgao']}), p. {t['pagina']}{secao}\n{t['texto']}")
    return "\n\n".join(partes)


def montar_mensagens(pergunta: str, trechos: list[dict], instrucoes: str = INSTRUCOES) -> list[dict]:
    return [
        {"role": "system", "content": instrucoes},
        {"role": "user", "content": f"Trechos recuperados:\n\n{montar_contexto(trechos)}\n\nPergunta: {pergunta}"},
    ]


def montar_mensagens_sem_rag(pergunta: str) -> list[dict]:
    return [
        {"role": "system", "content": PROMPT_SEM_RAG},
        {"role": "user", "content": pergunta},
    ]


@lru_cache(maxsize=1)
def _hf():
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(config.MODELO_HF)
    extra = {}
    if config.HF_4BIT and torch.cuda.is_available():
        # 4 bits (NF4): o Qwen2.5-7B cabe em ~5,5 GB de VRAM (RTX 4060 de 8 GB)
        from transformers import BitsAndBytesConfig
        extra["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16)
    modelo = AutoModelForCausalLM.from_pretrained(
        config.MODELO_HF, dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
        device_map={"": 0} if torch.cuda.is_available() else "cpu", **extra)
    return tok, modelo


def _gerar_hf(msgs):
    tok, modelo = _hf()
    entrada = tok.apply_chat_template(msgs, add_generation_prompt=True, return_tensors="pt",
                                      return_dict=True).to(modelo.device)
    saida = modelo.generate(**entrada, max_new_tokens=512, do_sample=False, repetition_penalty=1.05)
    return tok.decode(saida[0][entrada["input_ids"].shape[1]:], skip_special_tokens=True).strip()


def _post(url, corpo, cabecalhos=None, timeout: float = 180):
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "RUmo-UnB/1.0",
        **(cabecalhos or {}),
    }
    req = urllib.request.Request(url, data=json.dumps(corpo).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _gerar_ollama(msgs):
    r = _post(f"{config.OLLAMA_URL}/api/chat",
              {"model": config.MODELO_OLLAMA, "messages": msgs, "stream": False, "options": {"temperature": 0}})
    return r["message"]["content"].strip()


def _span_llm(nome: str):
    """Span de uma chamada ao LLM compatível com OpenAI (Groq/OpenRouter): modelo, provedor, tokens, custo."""
    return telemetria.span(nome, "LLM", atributos={
        "gen_ai.system": telemetria.provedor(config.OPENAI_URL), "gen_ai.operation.name": "chat",
        "gen_ai.request.model": config.OPENAI_MODEL, "gen_ai.request.temperature": 0})


def _gerar_openai(msgs):
    import os
    chave = os.environ.get("RUMO_OPENAI_KEY") or os.environ["OPENROUTER_API_KEY"]
    url = f"{config.OPENAI_URL.rstrip('/')}/chat/completions"
    with _span_llm("llm.gerar") as sp:
        sp.entradas({"mensagens": len(msgs)} if not telemetria.conteudo_ativo() else {"messages": msgs})
        r = _post(url,
                  {"model": config.OPENAI_MODEL, "messages": msgs, "temperature": 0},
                  {"Authorization": f"Bearer {chave}"},
                  timeout=config.OPENAI_TIMEOUT)
        sp.atributos(telemetria.uso_tokens(r.get("usage")))
        conteudo = r["choices"][0]["message"]["content"].strip()
        sp.saidas(telemetria.texto(conteudo))
    return conteudo


def gerar_openai_com_ferramentas(
    msgs: list[dict],
    tools: list[dict] | None = None,
    tool_choice: str | dict = "auto",
    timeout: float | None = None,
) -> dict:
    """Chama /chat/completions no protocolo Groq/OpenAI Local Tool Calling.

    Retorna o objeto ``choices[0]["message"]`` (que pode conter ``tool_calls``
    na etapa de seleção ou ``content`` na síntese pós-execução ``role: "tool"``).
    """
    import os
    chave = os.environ.get("RUMO_OPENAI_KEY") or os.environ["OPENROUTER_API_KEY"]
    url = f"{config.OPENAI_URL.rstrip('/')}/chat/completions"
    corpo: dict = {
        "model": config.OPENAI_MODEL,
        "messages": msgs,
        "temperature": 0,
    }
    if tools:
        corpo["tools"] = tools
        corpo["tool_choice"] = tool_choice
    prazo = config.OPENAI_TIMEOUT if timeout is None else min(float(timeout), float(config.OPENAI_TIMEOUT))
    with _span_llm("llm.ferramentas") as sp:
        sp.entradas({"mensagens": len(msgs), "ferramentas": [t.get("function", {}).get("name") for t in tools or []]})
        r = _post(url, corpo, {"Authorization": f"Bearer {chave}"}, timeout=prazo)
        sp.atributos(telemetria.uso_tokens(r.get("usage")))
        mensagem = r["choices"][0]["message"]
        sp.saidas({"tool_calls": [(tc.get("function") or {}).get("name") for tc in mensagem.get("tool_calls") or []]})
    return mensagem


def _gerar_extrativo(pergunta, trechos):
    """Sem LLM: devolve as frases dos trechos que mais compartilham termos com a pergunta."""
    from .indice import tokenizar
    termos = set(tokenizar(pergunta))
    candidatas = []
    for i, t in enumerate(trechos, start=1):
        for frase in re.split(r"(?<=[.;!?])\s+|\n", t["texto"]):
            frase = re.sub(r"^(?:[-–—*•]\s*)+", "", frase.strip())
            sobreposicao = len(termos & set(tokenizar(frase)))
            if sobreposicao and len(frase) > 25:
                candidatas.append((sobreposicao, i, frase))
    candidatas.sort(key=lambda x: -x[0])
    if not candidatas:
        return RECUSA
    return "\n".join(f"- {f} [{i}]" for _, i, f in candidatas[:4])


def _despachar_llm(msgs: list[dict], backend: str) -> str | None:
    """Despacha mensagens para o backend generativo configurado ou retorna None em modo extrativo."""
    if backend == "auto":
        backend = config.BACKEND
    if backend == "hf":
        return _gerar_hf(msgs)
    if backend == "ollama":
        return _gerar_ollama(msgs)
    if backend == "openai":
        return _gerar_openai(msgs)
    return None


def gerar_com_instrucoes(
    pergunta: str,
    trechos: list[dict],
    instrucoes: str = INSTRUCOES,
    backend: str = config.BACKEND,
) -> str:
    """Versão parametrizável da geração para permitir prompts dedicados por agente."""
    if not trechos:
        return RECUSA
    msgs = montar_mensagens(pergunta, trechos, instrucoes=instrucoes)
    resposta = _despachar_llm(msgs, backend)
    if resposta is not None:
        return resposta
    return _gerar_extrativo(pergunta, trechos)


def gerar(pergunta: str, trechos: list[dict], backend: str = config.BACKEND) -> str:
    return gerar_com_instrucoes(pergunta, trechos, instrucoes=INSTRUCOES, backend=backend)


def gerar_sem_rag(pergunta: str, backend: str = config.BACKEND) -> str:
    """Gera resposta com LLM puro (Sem RAG), sem contexto documental ou busca vetorial."""
    msgs = montar_mensagens_sem_rag(pergunta)
    resposta = _despachar_llm(msgs, backend)
    if resposta is not None:
        return resposta
    return "Modo sem RAG requer backend de LLM (hf, ollama ou openai)."


def _numeros_citados(resposta: str, n_trechos: int) -> list[int]:
    """Os [n] da resposta que apontam para um trecho que existe (de 1 a n_trechos)."""
    return sorted({int(n) for n in re.findall(r"\[(\d+)\]", resposta) if 0 < int(n) <= n_trechos})


def citacoes_usadas(resposta: str, trechos: list[dict]) -> list[dict]:
    """Lista as fontes efetivamente citadas na resposta (rastreabilidade)."""
    nums = _numeros_citados(resposta, len(trechos))
    return [{"n": n, **{k: trechos[n - 1].get(k, "") for k in (
                "doc_id", "titulo", "orgao", "pagina", "url", "chunk_id", "coleta",
            )}}
            for n in nums]


def eh_recusa(resposta: str) -> bool:
    """RN-03: a resposta é (ou contém) a recusa padrão."""
    return RECUSA.rstrip(".").lower() in resposta.lower()


def resposta_sem_citacao(resposta: str, trechos: list[dict]) -> bool:
    """RN-02: True quando a resposta afirma algo sem citar nenhum trecho válido.
    A recusa não cita fonte de propósito, então não conta como violação."""
    if eh_recusa(resposta):
        return False
    return not _numeros_citados(resposta, len(trechos))


PADRAO_VALOR = re.compile(r"R\$\s?\d+(?:[.,]\d+)?|\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b|\b\d{1,2}h(?:\d{2})?\b|\b[A-Z]{3}\d{4}\b|\b\d+(?:[.,]\d+)?\s?(?:créditos|horas|vagas|semestres)\b")


def _normalizar(v: str) -> str:
    return re.sub(r"\s+", "", v.lower()).replace(",00", "")


def valores_sem_fonte(resposta: str, trechos: list[dict]) -> list[str]:
    """Verificador de fidelidade: todo preço, data, horário, código de disciplina ou quantidade
    citado na resposta precisa aparecer em algum trecho recuperado. Os que não aparecem
    são devolvidos para o sistema alertar o estudante (possível alucinação)."""
    base = _normalizar(
        " ".join(
            f"{t.get('titulo', '')} {t.get('secao', '')} {t.get('texto', '')}"
            for t in trechos
        )
    )
    faltando = []
    for v in PADRAO_VALOR.findall(resposta):
        if _normalizar(v) not in base and v not in faltando:
            faltando.append(v)
    return faltando
