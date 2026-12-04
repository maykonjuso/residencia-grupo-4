# Como executar

## Requisitos

- Python 3.11 ou mais recente
- GPU NVIDIA com 8 GB para o LLM local (opcional: sem GPU, use `--backend extrativo`, `ollama` ou `openai`)
- Cerca de 12 GB livres em disco (modelos bge-m3 e Qwen2.5-7B)

## Passo a passo

```bash
# 1. ambiente
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 2. ingestão: baixa as fontes, extrai, divide, gera embeddings e indexa
cd rag
python -m rumo_rag ingerir

# 3. pergunta
python -m rumo_rag perguntar "Quanto um estudante de graduação paga no almoço do RU?"
python -m rumo_rag perguntar "O que tem no almoço de hoje?"
python -m rumo_rag perguntar "O que tem no almoço de hoje?" --data 2026-11-18

# 4. avaliação e demonstração
python -m rumo_rag avaliar
python -m rumo_rag demo
python exportar_demo.py           # atualiza os dados da demonstração na GitPage
```

## Opções

Os parâmetros de linha de comando e as variáveis de ambiente disponíveis para ajustar a busca e o backend de geração estão listados na **Tabela 1**.

Depois que a ingestão e a primeira execução baixarem os modelos do Hugging Face, as execuções
seguintes podem usar o cache local sem consultar o Hub:

```bash
HF_HUB_OFFLINE=1 python -m rumo_rag perguntar "Quanto um estudante paga no almoço?"
```

O modo offline exige que os modelos necessários já estejam no cache; se faltar algum arquivo,
a execução falha em vez de tentar baixá-lo. Essa variável controla apenas o acesso ao Hugging Face:
ela não bloqueia a coleta de documentos oficiais nem chamadas a serviços externos configurados
explicitamente.

| Opção | Exemplo | Efeito |
|---|---|---|
| `--eixo` | `--eixo ru` | Busca só no eixo RU, fluxo ou apoio |
| `-k` | `-k 8` | Número de trechos entregues ao LLM |
| `--backend` | `--backend extrativo` | `hf` (padrão, local), `ollama`, `openai` ou `extrativo` (sem LLM) |
| `--data` | `--data 2026-11-18` | Data de referência das perguntas de cardápio ("hoje" passa a ser essa data) |
| `--agentes` | `--agentes --trace` | Usa o orquestrador multiagentes e mostra o rastreamento |
| `RUMO_CARDAPIO_AUTO_FETCH` | `RUMO_CARDAPIO_AUTO_FETCH=0` | Não consulta o site do RU quando a semana pedida não está em `cardapio_semanal.json` |
| `RUMO_EMBEDDING` | `RUMO_EMBEDDING=intfloat/multilingual-e5-base` | Troca o modelo de embedding (refaça `ingerir`) |
| `RUMO_HF_MODEL` | `RUMO_HF_MODEL=Qwen/Qwen2.5-3B-Instruct` | Troca o LLM local |
| `RUMO_HF_4BIT` | `RUMO_HF_4BIT=0` | Desliga a quantização |
| `RUMO_OPENAI_URL`, `RUMO_OPENAI_MODEL`, `RUMO_OPENAI_KEY` | | API compatível com OpenAI |
| `OLLAMA_URL`, `RUMO_OLLAMA_MODEL` | `RUMO_OLLAMA_MODEL=qwen2.5:7b` | Ollama local |

<p class="legenda">Tabela 1. Opções da linha de comando e variáveis de ambiente.</p>

## Perguntas de cardápio

O cardápio não fica no índice: ele vem de `rag/dados/cardapio_semanal.json`, atualizado
pelo robô de coleta. Por isso, uma pergunta de cardápio ("O que tem no almoço de hoje?") não
passa pela busca, nem sem `--agentes`: a CLI chama a mesma ferramenta do Agente RU
(`cardapio_do_dia`, ou `montar_prato` quando a pergunta pede um prato com restrição) e cita o
PDF oficial da semana. Se a semana pedida não estiver no arquivo, a CLI consulta o site do RU;
se a UnB ainda não publicou o cardápio, a resposta é a recusa, com o motivo logo abaixo
(Issue #94).

### Histórico do cardápio

O `cardapio_semanal.json` guarda só a semana corrente e é sobrescrito a cada coleta. Para que
semanas anteriores não se percam, cada coleta grava também a mesma semana em
`rag/dados/cardapios/AAAA-MM-DD.json`, com o nome da segunda-feira da semana (Issue #98):

- **Nada é apagado.** O arquivo de uma semana só muda se o RU republicar o PDF dela.
- **Cada semana cita o próprio PDF oficial** (`fonte.url`) e o ID que teve no catálogo. As
  semanas de 02/11 (F08) e 09/11/2026 (F09), que saíram do catálogo e do índice, foram
  recompostas a partir dos PDFs oficiais; a de 09/11 bate item a item com o antigo chunk F09.
- **Só responde a data pedida.** Uma pergunta sobre 03/11 usa o histórico; uma pergunta sobre
  "hoje" nunca recebe o cardápio de outra semana: sem a semana corrente, a resposta é a recusa.
- O histórico não entra no índice de busca: é lido pelas mesmas ferramentas do Agente RU.
- **Onde ele cresce.** Toda coleta grava o histórico, seja a da linha de comando
  (`python -m rumo_rag.coleta cardapio`), seja a sincronização automática da API. Mas só entra
  no repositório o que alguém commitar por PR: o workflow de coleta está desabilitado (#102), e
  o que a API grava fica no disco do servidor. As semanas de 23/11 e 30/11/2026 ainda não estão
  no histórico versionado.

```bash
cd rag
python -m rumo_rag.coleta cardapio --estruturado --data 2026-11-09 --refeicao almoco   # JSON validado
python -m rumo_rag perguntar "O que teve no almoço?" --data 2026-11-09
# recompor uma semana passada a partir do PDF oficial, sem mexer no catálogo nem na semana corrente
python -m rumo_rag.coleta cardapio --historico --doc F09 \
  --url-pdf https://ru.unb.br/wp-content/uploads/2026/11/Gama-Semana-04-09-11-a-15-11.pdf \
  --pdf-local dados/originais/F09.pdf
```

## Testes automatizados

No ambiente leve (sem GPU, `torch` ou `chromadb`, o mesmo executado em `.github/workflows/testes.yml` a cada PR e push na `main`):

```bash
pip install -r requirements-api.txt -r requirements-dev.txt
cd rag
pytest -q
```

A cobertura de API e integração multiagente originalmente prevista como `test_api_agentes.py` na issue `#45` está concentrada em `rag/testes/test_api.py`.

## Rodar esta GitPage

```bash
mkdocs serve        # http://127.0.0.1:8000
mkdocs build        # gera site/
```

??? abstract "Histórico de revisão"

    | Data | Versão | Descrição | Autor |
    | :---: | :---: | --- | --- |
    | 02/12/2026 | 1.1 | Perguntas de cardápio na CLI sem `--agentes`; opções `--data`, `--agentes` e `RUMO_CARDAPIO_AUTO_FETCH` na Tabela 1 (Issue #94) | Gabriella Oliveira |
    | 02/12/2026 | 1.2 | Histórico do cardápio em `dados/cardapios/`: política, semanas de 02/11 a 16/11/2026 e comando `--historico` (Issue #98) | Gabriella Oliveira |
    | 02/12/2026 | 1.3 | Ambiente leve de testes (`requirements-dev.txt`), workflow `.github/workflows/testes.yml` e registro da cobertura em `test_api.py` (revisão `#45`) | Grupo 04 |
