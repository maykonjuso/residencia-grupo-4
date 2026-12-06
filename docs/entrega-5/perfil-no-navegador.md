# Perfil leve no navegador

Perguntado o preço, o RUmo devolvia a tabela dos quatro grupos e deixava a conta para a
pessoa. Com um perfil leve guardado no próprio navegador, ele devolve o número dela, destaca
sua trilha no cardápio e também guarda apenas os 4 campos operacionais das turmas extraídas
do Comprovante de Matrícula do SIGAA (issue `#66`, alinhada aos requisitos `RF01` — responder
em português sobre o RU e o fluxo — e `RF02` — recuperar trechos relevantes de fontes oficiais).

| Campo | Exemplo | Muda o quê |
|---|---|---|
| Trilha alimentar | vegetariano estrito | o cardápio mostra a sua opção primeiro, em destaque |
| Grupo de subsídio | Grupo II | "quanto custa o almoço?" responde R$ 4,50 e diz o grupo |
| Curso | Engenharia de Software | guardado localmente para consultas de fluxo |
| Semestre | 5º | guardado localmente para o grafo curricular |
| Disciplinas (`#59`) | `[{codigo, turma, horario, sala}]` | extraídas em RAM do Comprovante de Matrícula SIGAA (`POST /privacidade/extrair`) para responder `minha_agenda` sem salvar PII |

## Onde o perfil fica, e por que ele não sai de lá

O perfil fica no `localStorage`, na chave `rumo.perfil.v1`. Não existe conta de usuário no
mapa público, nenhum dado pessoal é coletado (em conformidade com o requisito `RNF06` — não
coletar dados pessoais / LGPD) e a pessoa apaga tudo com um botão.

A personalização acontece **no navegador**. O servidor só entrega dados iguais para todo
mundo, e o módulo escolhe o que é da pessoa:

```mermaid
sequenceDiagram
    participant N as Navegador (perfil no localStorage)
    participant A as API do RUmo
    N->>A: GET /precos
    A-->>N: tabela dos 4 grupos, com fonte (F04)
    Note over N: grupo II salvo → escolhe R$ 4,50
    N->>A: GET /cardapio?data=2026-11-09&refeicao=almoco
    A-->>N: cardápio por compartimento (#54)
    Note over N: trilha vegana → opção vegana primeiro, em destaque
```

O corpo do `POST /perguntar` é montado por uma lista fechada de campos (`pergunta`,
`contexto.campus`, `contexto.data`). O curso, que a API até aceitaria, também fica de fora:
quando o fluxo (#61) precisar dele, a decisão de enviar será tomada naquela issue, à vista da
pessoa.

## Como é preenchido

Não há formulário de cadastro. Na primeira vez que a pessoa pergunta preço, o Milton responde
a tabela como hoje e oferece "Quer que eu lembre seu grupo?", com os quatro grupos e um "Não,
obrigado". Quem recusa não é perguntado de novo (a recusa também fica só no navegador).

O perfil fica **sempre visível e editável** numa faixa no topo, com botão de apagar. É a
resposta ao risco da issue: perfil errado gera resposta errada com cara de certa. Por isso a
resposta personalizada sempre diz o grupo usado e cita a fonte:

> Almoço: R$ 4,50 — valor do Grupo II, o grupo salvo no seu perfil. [F04, p. 1]

Sem perfil, tudo funciona como antes.

## O que foi entregue

| Arquivo | Papel |
|---|---|
| `rag/web/rumo-perfil.js` | módulo ES sem dependências: guardar/apagar o perfil, resposta de preço, ordenação do cardápio, cliente da API que nunca envia o perfil, faixa do perfil e oferta do grupo |
| `rag/web/demo-perfil.html` | demonstração no estilo do chat do Milton, com o registro de tudo o que foi enviado ao servidor |
| `rag/web/rumo-personas.js` | três personas fictícias para demonstração e banca (`#125`): aplicar, detectar a ativa e voltar ao modo anônimo, usando só os campos do perfil |
| `rag/rumo_rag/coleta/precos.py` | tabela de preços por grupo extraída dos chunks do F04, com doc_id, página e chunk de cada valor |
| `rag/rumo_rag/api.py` | rotas `GET /precos`, `GET /cardapio`, `GET /privacidade/documento`, `POST /privacidade/extrair` (PDF em RAM sem disco) e `/web/` (arquivos estáticos) |

`GET /precos` e `GET /cardapio` não usam LLM nem recebem nada da pessoa, por isso não pedem o
token de `/perguntar`.

### Integração com o Milton (portal do Grupo 09)

O chat do Milton fica no portal do Grupo 09 (FcteMapping). Para usar o perfil, basta importar
o módulo servido pela API:

```js
import * as perfil from "https://<rumo-api>/web/rumo-perfil.js";

const api = perfil.criarCliente({ base: "https://<rumo-api>", token });
const minha = perfil.respostaDePreco(perfil.carregar(), await api.precos(), pergunta);
if (minha) mostrar(minha.texto);                       // resposta da pessoa
else mostrar((await api.perguntar(pergunta)).resposta); // resposta genérica, como hoje
```

## Como executar e verificar

### 1. Modo leve local (sem LLM / sem GPU)

```bash
source .venv/bin/activate
cd rag
RUMO_LLM_BACKEND=extrativo RUMO_BUSCA=bm25 RUMO_USAR_D1=0 uvicorn rumo_rag.api:app --port 8001
```

### 2. Com redação via LLM (OpenRouter / API compatível)

```bash
source .venv/bin/activate
cd rag
RUMO_LLM_BACKEND=openai RUMO_OPENAI_URL=https://openrouter.ai/api/v1 \
RUMO_OPENAI_MODEL=openrouter/free OPENROUTER_API_KEY='<sua-chave>' \
RUMO_BUSCA=bm25 RUMO_USAR_D1=0 uvicorn rumo_rag.api:app --port 8001
```

Depois, abra no navegador:

```text
http://localhost:8001/web/demo-perfil.html
```

### Roteiro de validação na interface

1. **Preço por grupo:** pergunte `"quanto custa o almoço?"` (vem a tabela e a oferta). Escolha **Grupo II** e pergunte de novo: `"Almoço: R$ 4,50 — valor do Grupo II…"`.
2. **Cardápio por trilha:** em **Editar**, escolha **Vegetariano estrito** — no cardápio da semana, a opção vegana sobe e fica destacada.
3. **Comprovante de Matrícula (SIGAA · `#59`):** leia o aviso LGPD exibido acima do seletor, selecione o PDF do Comprovante/Atestado de Matrícula e clique em **Extrair turmas (em memória)**. Apenas `codigo`, `turma`, `horario` e `sala` ficam salvos no `localStorage`; clique em **"minhas aulas (segunda)"** para consultar a agenda sem enviar dados pessoais (e note que Histórico Escolar é recusado).
4. **Apagar perfil:** a resposta volta ao comportamento genérico e remove também as turmas salvas no navegador.
5. **Transparência:** o quadro **"O que foi enviado ao servidor"** mostra cada requisição; `grupo`, `trilha`, `curso`, `semestre` e dados pessoais nunca aparecem.
6. **Personas (`#125`):** no seletor **Demonstração**, no topo, escolha uma persona e veja a faixa do perfil, o cardápio e a Minha Semana mudarem na hora. **Limpar perfil / modo anônimo** volta ao estado genérico.

### Personas de demonstração

Para apresentar o RUmo sem login e sem enviar um PDF de verdade, há três perfis fictícios.
As turmas são da oferta pública de 2026.2 da FCTE; a combinação delas é inventada, e nenhuma
persona tem nome, matrícula, CPF ou nota.

| Persona | Curso e semestre | Grupo | Trilha | Turmas | O que ela exercita |
|---|---|---|---|---|---|
| A · perfil completo | Eng. de Software, 6º | II (R$ 4,50) | vegetariano estrito | 5 | preço do grupo, destaque vegano, intervalo apertado e janela de RU |
| B · só comprovante | Eng. de Energia, 4º | I (isento) | padrão | 3 | refeição gratuita, quinta e sexta sem aula |
| C · sem documentos | Eng. Aeroespacial | IV (R$ 2,50) | ovolactovegetariano | — | Minha Semana vazia, cardápio ovolacto |

O histórico de aprovadas (Fluxograma) e as restrições de alergênicos ainda não têm campo no
perfil; estão anotados em `pendente` em cada persona e entram quando essas telas tiverem onde
guardá-los.

Testes automáticos:

```bash
cd rag
node --test web/rumo-perfil.test.mjs web/rumo-personas.test.mjs   # módulo do navegador (Node 18+)
python -m unittest testes.test_perfil_api -v       # tabela de preços e rotas
```

---

??? abstract "Histórico de revisão"

    | Data | Versão | Descrição | Autor |
    | :---: | :---: | --- | --- |
    | 18/11/2026 | 1.0 | Perfil leve no navegador: armazenamento local, preço por grupo, destaque da trilha e rotas de dados (#66) | Kyara Esteves |
    | 30/11/2026 | 1.1 | Integração com extração efêmera de turmas do Comprovante de Matrícula SIGAA (`POST /privacidade/extrair`, `#59`) e conciliação com `GET /cardapio` multiagente | Gabriel Maciel |
    | 04/12/2026 | 1.2 | Personas fictícias pré-configuradas e modo anônimo para demonstração (`#125`) | Kyara Esteves |
