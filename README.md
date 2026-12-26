# b3-transmissao-rag

**English summary.** An LLM system over the public filings (CVM) of three Brazilian power-transmission companies: Taesa,
ISA Energia and Alupar. A local model extracts events from 571 filings, a hybrid retriever (BM25 + bge-m3) answers
questions with mandatory page citations, and every claim is measured against a reviewed gold set with bootstrap confidence
intervals. All LLM calls are recorded, so CI re-runs the evaluations without a model and `uv run demo` works on a fresh
clone with no API key. It found that these companies went from borrowing ~1 point **above** the Brazilian inflation-linked
Treasury bond (NTN-B) in 2019–2021 to borrowing **below** it in 2024–2026.

---

IA sobre os documentos públicos que Taesa, ISA Energia e Alupar entregam à CVM: extração de eventos com LLM local,
dívida contra o Tesouro IPCA+ e perguntas respondidas com citação, tudo medido contra gabarito.

![A tela: dívida contra o Tesouro, eventos e perguntas com citação](docs/img/demo.gif)

## A descoberta

Cada ponto é uma debênture em IPCA: a taxa da série menos a NTN-B de vencimento mais próximo, na data do bookbuilding.

| Período | Séries | Spread médio sobre a NTN-B |
|---|---|---|
| 2019–2021 | 11 | **+1,08 ponto** |
| 2024–2026 | 16 | **−0,44 ponto** |

![Spread das debêntures sobre a NTN-B](docs/resultados/spread-vs-ntnb.svg)

**As transmissoras passaram a captar abaixo do Tesouro IPCA+.** As 35 séries são debêntures incentivadas, isentas
de IR. A isenção ajuda a explicar uma taxa abaixo do Tesouro, mas sozinha não explica a queda, porque já existia em
2019–2021. A causa da queda continua em aberto. Em 2 das 35 séries, a NTN-B mais próxima vence a
mais de 2 anos da série (ponto vazado: comparação aproximada). Os vencimentos vêm de documentos da CVM, listados no
[diário 09](docs/diario/09-vencimentos.md). As 171 séries que o modelo achou foram conferidas uma a uma contra o PDF, e 58
ficaram; o porquê de cada exclusão está no [diário 04](docs/diario/04-dados-e-extracao.md).

## Rodar

Precisa só do [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/medowlucas/b3-transmissao-rag
cd b3-transmissao-rag
uv run demo            # abre http://127.0.0.1:8000: sem LM Studio, sem chave e sem baixar dados ou modelos
```

O modo demonstração responde as 10 perguntas prontas pelas gravações. Uma pergunta nova mostra os trechos que a busca
encontrou e avisa que a resposta escrita precisa do modelo local.

Com o [LM Studio](https://lmstudio.ai/) ligado (`qwen3-14b` e `text-embedding-bge-m3`), tudo funciona ao vivo:

```bash
uv run b3tx serve                      # a tela com o modelo local
uv run b3tx ask "Qual o deságio da Taesa no leilão de 2024?"
uv run b3tx mcp                        # servidor MCP no stdio (ver abaixo)
uv run pytest -q                       # 287 testes, nenhum usa rede ou modelo
```

## O que o projeto mostra

| Parte | Como | Onde |
|---|---|---|
| **Extração estruturada** | LangChain com saída em JSON Schema; um esquema por tipo de evento (v2) contra um esquema plano (v1) | [`src/b3tx/extract/`](src/b3tx/extract/) |
| **RAG com citação** | BM25 próprio + vetores bge-m3 + fusão de rankings (RRF); a resposta precisa citar `[n]`, sem trecho ela diz que não encontrou, nunca recomenda investimento | [`src/b3tx/rag/`](src/b3tx/rag/) |
| **Avaliação honesta** | gabaritos revisados, intervalo de confiança por bootstrap, uma comparação principal por parte, ajuste só no `dev` | [`docs/resultados/`](docs/resultados/) |
| **LLM como juiz, calibrado** | Mistral Small 24B (não responde nenhuma pergunta) contra 30 respostas marcadas: concordância e kappa de Cohen | [`src/b3tx/eval/judge.py`](src/b3tx/eval/judge.py) |
| **Reprodutibilidade** | toda chamada ao LLM e aos embeddings é gravada; o CI refaz as avaliações em `replay` e confere os números publicados | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |
| **Observabilidade** | experimentos enviados ao Langfuse (datasets, runs e scores) | [`src/b3tx/eval/langfuse_rag.py`](src/b3tx/eval/langfuse_rag.py) |
| **MCP** | `search_documents`, `list_events` e `debt_spread` para qualquer cliente MCP | [`src/b3tx/app/mcp_server.py`](src/b3tx/app/mcp_server.py) |

```mermaid
flowchart LR
  CVM[CVM: 571 PDFs] --> PAGES[páginas de texto]
  TD[Tesouro Direto: NTN-B] --> SPREAD
  PAGES --> EXTRACT[extração: Qwen3 14B, esquema v2]
  EXTRACT --> REVIEW[dívida conferida à mão] --> SPREAD[spread sobre a NTN-B]
  PAGES --> CHUNKS[3.743 trechos] --> HYBRID[BM25 + bge-m3 + RRF]
  HYBRID --> ANSWER[resposta com citação]
  ANSWER --> JUDGE[juiz calibrado]
  SPREAD --> SNAP[(snapshot/ + gravações)]
  EXTRACT --> SNAP
  CHUNKS --> SNAP
  SNAP --> SCREEN[tela FastAPI + ECharts]
  SNAP --> MCP[servidor MCP]
```

## Resultados

Todos com intervalo de 95% por bootstrap. Os gráficos saem de `scripts/graficos_avaliacao.py`, e um teste confere que batem com os números publicados. Definições e tabelas completas em [`docs/resultados/`](docs/resultados/).

**Extração** (40 documentos do gabarito, [detalhes](docs/resultados/extracao.md))

![Extração: acerto por modelo e esquema, com intervalo de 95%](docs/resultados/avaliacao-extracao.svg)

| Modelo · esquema | Tipos certos | Campos certos | Campos inventados | Tempo por documento |
|---|---|---|---|---|
| Qwen3 14B · v1 | 0,42 | 0,19 | 0,67 | 18 s |
| **Qwen3 14B · v2** | **0,80** | **0,57** | **0,38** | 45 s |
| gpt-oss 20B · v2 | 0,78 | 0,36 | 0,52 | 4 s |

O esquema pesa mais que o modelo: com o mesmo Qwen3, v2 sobe os campos certos em **+0,37 [0,17–0,61]**.

**Busca** (68 perguntas do `test`, [detalhes](docs/resultados/busca.md))

![Busca: BM25, vetorial e híbrida, com intervalo de 95%](docs/resultados/avaliacao-busca.svg)

| Busca | Acerto nos 5 primeiros | MRR@10 |
|---|---|---|
| BM25 | 0,85 | 0,70 |
| Vetorial (bge-m3) | 0,91 | 0,79 |
| **Híbrida** | **0,93** | **0,80** |

**Respostas** (75 perguntas do `test`, [detalhes](docs/resultados/respostas.md))

![Respostas: Qwen3 e gpt-oss, com intervalo de 95%](docs/resultados/avaliacao-respostas.svg)

| Modelo | Respondidas | Cita a página certa | Fiéis (juiz) | Recusa fora do acervo |
|---|---|---|---|---|
| Qwen3 14B | 0,93 | 0,92 | 0,94 | 1,00 |
| gpt-oss 20B | 0,88 | 0,90 | 0,90 | 1,00 |

### No Langfuse

As três avaliações viram datasets e experimentos no Langfuse, um experimento por busca ou por modelo, com as notas de
cada pergunta. Os números batem com as tabelas acima.

![Experimentos da busca no Langfuse: BM25, vetorial e híbrida](docs/img/langfuse-busca.jpg)

![Respostas do gpt-oss e do Qwen3 lado a lado no Langfuse, com as recusas das perguntas fora do acervo](docs/img/langfuse-respostas.jpg)

O Langfuse roda na própria máquina, pelo `docker-compose.yml` oficial, sem conta na nuvem. Com as chaves do projeto
local em `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` e `LANGFUSE_HOST=http://localhost:3000`, os comandos
`eval-extraction`, `eval-retrieval` e `eval-answers` com `LLM_CACHE_MODE=replay` enviam tudo a partir das gravações, sem
modelo ligado. Por isso a latência aparece como quase zero e o custo como "not recorded": os experimentos são
repetições das rodadas gravadas.

### O que esses números não dizem

- **Gabarito, perguntas e marcações do juiz foram pré-revisados por IA** (subagentes do Claude, lendo o texto de cada
  página) **e aprovados pelo autor**, não anotados à mão do zero. Os relatórios dizem isso.
- **O juiz foi ajustado contra as mesmas 30 marcações** que medem a concordância (0,97, kappa 0,65 [0,00–1,00]), e essas
  respostas são do `test`.
- **As perguntas da busca foram geradas a partir do trecho**, e repetem as palavras dele: isso favorece o BM25.

## Decisões

- **Sem banco vetorial (Chroma, Pinecone).** São 3.743 trechos: a matriz de vetores cabe em 8 MB e a busca é um produto
  de matrizes em numpy. Um banco vetorial acrescentaria um serviço sem ganho, e tiraria a busca do retrato versionado que
  o CI usa.
- **Modelos locais (LM Studio).** Nenhuma chave de API, nenhum custo por token, e o projeto roda inteiro na máquina.
- **O repositório é a fonte da verdade.** Gabaritos, perguntas, marcações e gravações ficam versionados; o Langfuse serve
  para ver os experimentos, não para guardar o que o CI confere.

Todas as decisões, com o que cada uma custa, estão em [`DECISOES.md`](DECISOES.md).

## O caminho

O projeto foi feito em etapas, com um diário por etapa:
[01 ideia e escopo](docs/diario/01-ideia-e-escopo.md) ·
[02 pre-mortem](docs/diario/02-pre-mortem.md) ·
[03 teste dos dados e dos modelos](docs/diario/03-teste-dos-dados-e-modelos.md) ·
[04 dados e extração](docs/diario/04-dados-e-extracao.md) ·
[05 busca e respostas](docs/diario/05-busca-e-respostas.md) ·
[06 tela e demonstração](docs/diario/06-tela-e-demo.md) ·
[07 gráficos e Langfuse](docs/diario/07-graficos-e-langfuse.md) ·
[08 pendências](docs/diario/08-pendencias.md) ·
[09 vencimentos](docs/diario/09-vencimentos.md).
O desenho está em [`docs/design/`](docs/design/) e os planos em [`docs/plano/`](docs/plano/).

> Dados públicos da CVM e do Tesouro Direto. Não é recomendação de investimento.
