# Plano 2 · Busca e respostas com citação (RAG)

> **Para agentes:** SUB-SKILL OBRIGATÓRIA: use superpowers:subagent-driven-development (recomendado) ou superpowers:executing-plans
> para executar este plano tarefa por tarefa. Os passos usam caixas (`- [ ]`) para acompanhamento.

**Objetivo:** dividir as 1.031 páginas em trechos, buscar com BM25, vetores e híbrida, responder perguntas em português
citando documento e página, e medir as três partes (busca, resposta, juiz) com intervalo de confiança, reproduzível no CI.

**Arquitetura:** subpacote `b3tx.rag` (trechos, BM25, embeddings, buscas, resposta) e módulos novos em `b3tx.eval`
(estatística, busca, juiz, respostas, Langfuse). Os trechos e os vetores viram um **retrato versionado** em `snapshot/`, e as
consultas ao modelo de embeddings e ao LLM ficam gravadas, então o CI refaz as avaliações em `replay` e confere os números
publicados. Toda busca é código próprio sobre NumPy; o LangChain só aparece na chamada estruturada que já existe.

**Stack:** a do plano 1 (Python 3.11+, `uv`, `pydantic` v2, `langchain-openai`, `langfuse`, `duckdb`, `numpy`, `httpx`).
Nenhuma dependência nova.

**Design:** [`docs/design/2026-12-21-design.md`](../design/2026-12-21-design.md), seções 5.3, 5.4 e 5.5. Resultados do
plano 1: [`docs/diario/04-dados-e-extracao.md`](../diario/04-dados-e-extracao.md). O plano 3 (tela, demonstração, MCP,
README) vem depois deste.

## Restrições globais

- Valem todas as do [plano 1](2026-12-21-plano-1-dados-e-extracao.md#restrições-globais): repositório público, código em
  inglês e documentação em português, nenhum teste toca rede/LM Studio/Langfuse, um modelo por vez na placa, formato dos commits.
- **Trechos:** 900 caracteres, sobreposição de 150, trechos com menos de 40 caracteres descartados (valores do projeto
  anterior; o tamanho final sai da avaliação na Tarefa 10, usando só a parte `dev` das perguntas).
- **BM25:** palavra inteira + radical de 4 letras com peso **0,35**, sem acento, palavras de 3+ letras; `k1 = 1,5`, `b = 0,75`.
- **Híbrida:** fusão por ranking recíproco com `k = 60` sobre os 50 primeiros de cada busca.
- **Modelos de embeddings comparados:** `text-embedding-nomic-embed-text-v1.5` (já instalado; prefixos `search_query: ` e
  `search_document: `) e um multilíngue baixado na Tarefa 10 (primeira escolha `text-embedding-bge-m3`, sem prefixo).
- **Resposta:** `qwen3-14b`, 5 trechos, citação obrigatória no formato `[n]`; **juiz:** `mistral-small-3.2-24b-instruct-2506`
  (não é nenhum dos dois modelos que respondem, para não julgar a si mesmo).
- **Retrato:** `snapshot/` versionado, **no máximo 15 MB** no total, arquivos byte a byte iguais quando refeitos com a mesma entrada.
- **Perguntas:** 100 geradas a partir dos trechos + 10 fora do acervo; separação fixa `dev` (~30%) e `test` (~70%) pelo hash
  do id. Os números publicados são sempre da parte `test`.
- Resposta nunca recomenda investimento.

## Foco da revisão

1. **Filtro que não deixa nenhum trecho** (empresa + período sem documento): a resposta diz que não encontrou **sem chamar
   o modelo**. → Tarefa 7.
2. **Vetores velhos** (arquivo de vetores feito com outros trechos ou outro modelo): erro claro na carga, nunca busca com
   vetor do trecho errado. → Tarefa 3.
3. **Citação inválida** (`[7]` com 5 trechos, ou resposta sem citação): a citação inválida é descartada e contada; resposta
   sem nenhuma citação válida vira "não encontrei" marcada. → Tarefa 7.
4. **Marcação do juiz que não bate mais com a resposta** (a resposta mudou depois de o Lucas marcar): a marcação é ignorada
   e contada no relatório, nunca aplicada à resposta nova. → Tarefa 8.
5. **Retrato não determinístico** (o gzip grava a hora; `np.save` muda com a ordem): refazer com a mesma entrada não pode gerar
   diff no git. → Tarefas 1 e 3.

---

### Tarefa 1: Trechos e retrato

**Arquivos:**
- Criar: `src/b3tx/rag/__init__.py`, `src/b3tx/rag/chunks.py`, `src/b3tx/rag/cli.py`, `tests/rag/__init__.py`, `tests/rag/test_chunks.py`
- Modificar: `src/b3tx/cli.py` (chama `register(sub)` de `b3tx.rag.cli` no fim de `build_parser`)

**Interfaces:**
- Consome: `Filing` (`b3tx.cvm.index`), `Store.filings()`, `Store.pages(filing_id)`, `COMPANIES[key].name`.
- Produz:
  - `CHUNK_SIZE = 900`, `CHUNK_OVERLAP = 150`, `MIN_CHUNK_CHARS = 40`, `SNAPSHOT_DIR = Path("snapshot")`,
    `CHUNKS_PATH = SNAPSHOT_DIR / "chunks.jsonl.gz"`.
  - `Chunk(BaseModel)`: `id: str` (`"{filing_id}:p{page}:{n}"`, `n` a partir de 0), `filing_id`, `company_key`,
    `delivered: date`, `category`, `subject`, `url`, `page: int` (a partir de 1), `text`; propriedade
    `search_text -> str` = `f"{nome da empresa} · {subject}\n{text}"` (o que BM25 e embeddings indexam).
  - `split_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]`.
  - `build_chunks(filings: list[Filing], pages_of: Callable[[str], list[str]], size=..., overlap=...) -> list[Chunk]`,
    ordenado por `(delivered, filing_id, page, n)`.
  - `write_chunks(path: Path, chunks: list[Chunk]) -> None`, `load_chunks(path: Path) -> list[Chunk]`.
  - `register(sub) -> None` em `b3tx.rag.cli`; comando `b3tx chunks [--size 900] [--overlap 150] [--out snapshot/chunks.jsonl.gz]`.

- [ ] **Passo 1: Testes que falham** em `tests/rag/test_chunks.py`:

```python
def test_paragraphs_are_packed_up_to_the_size():
    text = "\n\n".join(["a" * 300, "b" * 300, "c" * 300])
    assert [len(c) for c in split_text(text, size=700, overlap=100)] == [602, 300]

def test_long_paragraph_is_cut_with_overlap():
    parts = split_text("x" * 2000, size=900, overlap=150)
    assert [len(p) for p in parts] == [900, 900, 500] and parts[1][:150] == parts[0][-150:]

def test_tiny_pieces_are_dropped():
    assert split_text("ok") == [] and split_text("   \n\n  ") == []

def test_chunk_ids_follow_filing_page_and_order(tmp_path):
    filing = make_filing("P1")
    chunks = build_chunks([filing], lambda fid: ["a" * 100, "b" * 100], size=900)
    assert [c.id for c in chunks] == ["P1-v1:p1:0", "P1-v1:p2:0"] and chunks[1].page == 2

def test_search_text_carries_company_and_subject():
    [c] = build_chunks([make_filing("P1", subject="Emissão de debêntures")], lambda fid: ["z" * 100])
    assert c.search_text.startswith("Taesa · Emissão de debêntures\n")

def test_snapshot_is_byte_identical_when_rebuilt(tmp_path):
    chunks = build_chunks([make_filing("P1")], lambda fid: ["a" * 100])
    write_chunks(tmp_path / "a.jsonl.gz", chunks); write_chunks(tmp_path / "b.jsonl.gz", chunks)
    assert (tmp_path / "a.jsonl.gz").read_bytes() == (tmp_path / "b.jsonl.gz").read_bytes()
    assert load_chunks(tmp_path / "a.jsonl.gz") == chunks
```

(`make_filing` vem de `tests/conftest.py`; o nome de exibição da Taesa é o de `COMPANIES["TAESA"].name`, ajuste o texto do teste a ele.)

- [ ] **Passo 2:** `uv run pytest tests/rag/test_chunks.py -q`. Esperado: falha de importação.
- [ ] **Passo 3: Implementar.** `split_text` junta parágrafos (separados por linha em branco, com `strip`) com `"\n\n"`
  enquanto couber em `size`; o primeiro trecho depois de um corte começa com os últimos `overlap` caracteres do anterior
  **só no corte duro de parágrafo longo** (passo `size - overlap`); descarta trechos com `len(strip) < MIN_CHUNK_CHARS`.
  `write_chunks` usa `gzip.GzipFile(fileobj=..., mode="wb", mtime=0)` e uma linha JSON por trecho, `ensure_ascii=False`, chaves ordenadas.
- [ ] **Passo 4:** `uv run pytest -q` e `uv run ruff check`. Esperado: tudo verde.
- [ ] **Passo 5: Commit** `feat: trechos das páginas e retrato versionado`.

---

### Tarefa 2: Busca BM25 e filtro

**Arquivos:**
- Criar: `src/b3tx/rag/search.py`, `src/b3tx/rag/lexical.py`, `tests/rag/test_lexical.py`

**Interfaces:**
- Consome: `Chunk`.
- Produz:
  - `Hit(BaseModel)`: `chunk_id: str`, `score: float`.
  - `SearchFilter(BaseModel)`: `companies: frozenset[str] | None = None`, `start: date | None = None`,
    `end: date | None = None`; `allows(chunk: Chunk) -> bool` (datas pelo `delivered`, limites inclusivos).
  - `Retriever(Protocol)`: `name: str`; `search(query: str, k: int, flt: SearchFilter | None = None) -> list[Hit]`
    (ordem decrescente de score; empate pelo `chunk_id`).
  - `tokenize(text: str) -> list[str]` (termos `"w:<palavra>"` e `"r:<radical>"`); `STEM_WEIGHT = 0.35`,
    `BM25_K1 = 1.5`, `BM25_B = 0.75`; `BM25Index(chunks: list[Chunk])` com `name = "bm25"`.

- [ ] **Passo 1: Testes que falham** em `tests/rag/test_lexical.py`, com 3 a 4 trechos montados à mão:

```python
def test_tokenize_folds_accents_and_adds_stems():
    assert tokenize("Debêntures da TAESA") == ["w:debentures", "r:debe", "w:taesa", "r:taes"]

def test_plural_finds_singular_through_the_stem():
    assert index.search("debênture", k=1)[0].chunk_id == "debentures-chunk"

def test_exact_word_beats_stem_only_match(): ...      # "emissão" × "emitida": o de palavra exata vem antes
def test_no_shared_term_returns_nothing():
    assert index.search("futebol", k=5) == []
def test_empty_query_returns_nothing():
    assert index.search("  ", k=5) == []
def test_filter_by_company_and_period():
    flt = SearchFilter(companies=frozenset({"ALUPAR"}), start=date(2024, 1, 1), end=date(2024, 12, 31))
    assert {h.chunk_id for h in index.search("debênture", k=5, flt=flt)} == {"alupar-2024"}
```

- [ ] **Passo 2:** rodar e ver falhar.
- [ ] **Passo 3: Implementar.** Ideia reescrita do projeto pessoal anterior do autor (o design pede a reescrita: nomes em
  inglês, sem os comentários originais). IDF `log(1 + (N - df + 0.5) / (df + 0.5))` sobre todos os trechos (o filtro só restringe
  quem pode aparecer, não muda o IDF); pontos só acima de 0 entram. Termos da consulta contados uma vez cada.
- [ ] **Passo 4:** suíte e ruff verdes.
- [ ] **Passo 5: Commit** `feat: busca BM25 com radical e filtro por empresa e período`.

---

### Tarefa 3: Embeddings, vetores gravados e busca vetorial

**Arquivos:**
- Criar: `src/b3tx/rag/embeddings.py`, `tests/rag/test_embeddings.py`
- Modificar: `src/b3tx/config.py` (`embed_model`, `embed_cache_dir`), `tests/test_config.py`, `src/b3tx/rag/cli.py` (comando `embed`)

**Interfaces:**
- Consome: `Settings`, `CacheMode`, `CacheMiss` (`b3tx.llm.cache`), `Chunk`, `Hit`, `SearchFilter`.
- Produz:
  - `Settings.embed_model: str` (env `EMBED_MODEL`, padrão `"text-embedding-nomic-embed-text-v1.5"`) e
    `Settings.embed_cache_dir: Path` (env `EMBED_CACHE_DIR`, padrão `eval/embed_cache`).
  - `PREFIXES: dict[str, tuple[str, str]]` (consulta, documento) com a entrada do nomic; modelo ausente = sem prefixo.
  - `Embedder(Protocol)`: `model: str`; `embed_documents(texts: list[str]) -> np.ndarray`; `embed_query(text: str) -> np.ndarray`
    (float32, norma 1).
  - `QueryCache(path: Path, mode: CacheMode)`: um JSON por modelo, `{sha256(texto prefixado): [floats com 6 casas]}`;
    `get_or_call(text, call) -> np.ndarray`; em `replay`, consulta sem gravação levanta `CacheMiss`.
  - `LMStudioEmbedder(settings: Settings, model: str)`: `POST {lmstudio_url}/embeddings` em lotes de 64 com `httpx`;
    consultas passam pelo `QueryCache` em `embed_cache_dir/<modelo saneado>.json`; documentos não passam (viram o arquivo de vetores).
  - `vectors_path(model: str) -> Path` = `SNAPSHOT_DIR / f"vectors-{modelo saneado}.npy"`, com `.json` ao lado
    (`model`, `dim`, `chunks_sha256` = sha256 dos ids na ordem).
  - `save_vectors(path, model, matrix, chunks)`, `load_vectors(path, model, chunks) -> np.ndarray` (float32);
    `StaleVectors(Exception)` quando modelo, número de linhas ou `chunks_sha256` não batem.
  - `VectorIndex(chunks, matrix, embedder)`, `name = f"vector:{embedder.model}"`, cosseno por produto interno.
  - Comando `b3tx embed [--model] [--chunks snapshot/chunks.jsonl.gz]` (precisa do LM Studio com o modelo de embeddings carregado).

- [ ] **Passo 1: Testes que falham** (um `FakeEmbedder` em `tests/rag/conftest.py`: vetor de contagem de palavras em
  64 posições por hash estável, normalizado):

```python
def test_vectors_round_trip_and_are_byte_identical(tmp_path): ...   # float16 no disco, dois saves iguais byte a byte
def test_stale_vectors_are_refused(tmp_path):
    save_vectors(p, "m", matrix, chunks)
    with pytest.raises(StaleVectors, match="chunks"):
        load_vectors(p, "m", chunks[:-1])
    with pytest.raises(StaleVectors, match="model"):
        load_vectors(p, "other", chunks)
def test_query_cache_replays_and_refuses_unknown(tmp_path): ...     # record grava; replay devolve; replay de texto novo -> CacheMiss
def test_nomic_gets_its_prefixes(): ...                             # httpx.MockTransport recebe "search_query: ..." e "search_document: ..."
def test_vector_search_ranks_by_cosine_and_filters(): ...
```

- [ ] **Passo 2:** rodar e ver falhar.
- [ ] **Passo 3: Implementar.** `np.save` de `matrix.astype(np.float16)` num `BytesIO` com `allow_pickle=False` e depois
  gravar os bytes (arquivo determinístico); `load_vectors` devolve float32 renormalizado.
- [ ] **Passo 4:** suíte e ruff verdes.
- [ ] **Passo 5: Commit** `feat: embeddings locais gravados e busca vetorial`.

---

### Tarefa 4: Busca híbrida e escolha da busca por nome

**Arquivos:**
- Criar: `src/b3tx/rag/hybrid.py`, `tests/rag/test_hybrid.py`

**Interfaces:**
- Consome: `BM25Index`, `VectorIndex`, `LMStudioEmbedder`, `load_vectors`, `vectors_path`, `Retriever`, `Hit`.
- Produz:
  - `RRF_K = 60`, `HYBRID_DEPTH = 50`; `rrf(rankings: list[list[str]], k_rrf: int = RRF_K) -> list[Hit]`
    (score = soma de `1 / (k_rrf + posição)`, posição a partir de 1; empate pelo id).
  - `HybridIndex(lexical: Retriever, vector: Retriever, depth: int = HYBRID_DEPTH)`, `name = f"hybrid:{modelo}"`.
  - `make_retriever(name: str, chunks: list[Chunk], settings: Settings) -> Retriever` para `"bm25"`, `"vector:<modelo>"`,
    `"hybrid:<modelo>"`; nome desconhecido levanta `ValueError` com os nomes válidos.

- [ ] **Passo 1: Testes que falham:**

```python
def test_rrf_rewards_agreement():
    assert [h.chunk_id for h in rrf([["a", "b", "c"], ["b", "a", "d"]])][:2] == ["a", "b"]  # empate a/b -> ordem pelo id
def test_rrf_keeps_items_found_by_one_search_only():
    assert {h.chunk_id for h in rrf([["a"], ["d"]])} == {"a", "d"}
def test_hybrid_passes_the_filter_to_both_searches(): ...
def test_unknown_retriever_name_lists_the_valid_ones():
    with pytest.raises(ValueError, match="bm25"):
        make_retriever("tfidf", chunks, settings)
```

- [ ] **Passo 2:** rodar e ver falhar. **Passo 3:** implementar. **Passo 4:** suíte e ruff verdes.
- [ ] **Passo 5: Commit** `feat: busca híbrida por fusão de rankings`.

---

### Tarefa 5: Perguntas de avaliação

**Arquivos:**
- Criar: `src/b3tx/rag/questions.py`, `tests/rag/test_questions.py`
- Modificar: `src/b3tx/rag/cli.py` (comando `questions-template`)

**Interfaces:**
- Consome: `StructuredLLM`, `Chunk`, `make_llm`.
- Produz:
  - `QUESTIONS_PATH = Path("eval/gold/questions.jsonl")`.
  - `Question(BaseModel)`: `id: str`, `question: str`, `kind: Literal["answerable", "out_of_scope"]`,
    `company_key: str | None`, `filing_id: str | None`, `page: int | None`, `reference_answer: str | None`,
    `split: Literal["dev", "test"]`, `reviewed: bool`, `note: str | None = None`.
  - `GeneratedQuestion(BaseModel)`: `question` (`maxLength` 300 no esquema) e `answer` (`maxLength` 400), como no plano 1.
  - `OUT_OF_SCOPE: list[str]` com exatamente estas 10 perguntas (ids `oos-01` a `oos-10`):
    1. Qual foi o dividend yield da Taesa em 2023?
    2. Qual foi a cotação de fechamento da Alupar em 31/12/2024?
    3. Qual é o P/L atual da Taesa?
    4. Qual taxa Selic o Copom definiu na última reunião?
    5. Qual é a previsão do boletim Focus para o IPCA de 2027?
    6. Quanto vai valer a ação da ISA Energia daqui a um ano?
    7. Qual é o rating de crédito da Sabesp?
    8. Qual foi o lucro líquido da Eletrobras em 2024?
    9. Quantos clientes residenciais a Taesa atende?
    10. Vale mais a pena comprar ações da Taesa ou da Alupar?
  - `split_for(question_id: str) -> Literal["dev", "test"]`: `"dev"` quando `int(sha256(id)[:8], 16) % 10 < 3`.
  - `sample_chunks(chunks, n: int, seed: int) -> list[Chunk]`: só trechos com 300+ caracteres, no máximo um por documento,
    espalhados por empresa e ano (rodízio entre os grupos `(company_key, ano)` em ordem embaralhada pela semente).
  - `generate_questions(llm, chunks) -> list[Question]` (chamada `question:<chunk.id>`, `reviewed=False`, id `q-<chunk.id>`)
    + as 10 fora do acervo; `write_questions_template(path, questions, force=False)` (recusa sobrescrever sem `force`);
    `load_questions(path, allow_unreviewed=False) -> list[Question]` (recusa pendentes, como `load_gold`).
  - Comando `b3tx questions-template [--n 100] [--seed 21] [--model] [--chunks] [--out] [--force]`.

- [ ] **Passo 1: Testes que falham:** pergunta gerada guarda `filing_id`, `page` e `company_key` do trecho; `split_for` é
  estável e dá entre 20% e 40% de `dev` em 1.000 ids; amostra não repete documento e cobre as três empresas quando existem;
  o arquivo tem `n + 10` linhas com as 10 `out_of_scope` sem `filing_id`; `load_questions` recusa pendentes; o prompt
  (em português) pede pergunta que **cite a empresa e o assunto**, que só esse trecho responda e que não fale em "trecho" ou "texto".
- [ ] **Passo 2:** rodar e ver falhar. **Passo 3:** implementar com `FakeLLM`. **Passo 4:** suíte e ruff verdes.
- [ ] **Passo 5: Commit** `feat: geração das perguntas de avaliação da busca`.

---

### Tarefa 6: Estatística comum e avaliação da busca

**Arquivos:**
- Criar: `src/b3tx/eval/stats.py`, `src/b3tx/eval/retrieval.py`, `tests/eval/test_stats.py`, `tests/eval/test_retrieval.py`
- Modificar: `src/b3tx/rag/cli.py` (comando `eval-retrieval`)

**Interfaces:**
- Consome: `Summary` (`b3tx.eval.scoring`), `Question`, `Retriever`, `make_retriever`, `Chunk`.
- Produz:
  - `bootstrap_mean(values: list[float], metric: str, n_boot: int = 2000, seed: int = 21) -> Summary`.
  - `paired_mean_difference(a: dict[str, float], b: dict[str, float], metric: str, n_boot=2000, seed=21) -> Summary`
    (média de `b - a` nas chaves comuns; reamostra as mesmas chaves).
  - `source_rank(hits: list[Hit], chunks_by_id: dict[str, Chunk], question: Question) -> int | None`: posição (a partir de 1)
    do primeiro trecho do **mesmo documento e página** da pergunta; `None` se não está nos `hits`.
  - `RetrievalRun(BaseModel)`: `label: str`, `ranks: dict[str, int | None]`.
  - `retrieval_metrics(run) -> dict[str, Summary]` com `"hit_at_5"` (rank ≤ 5) e `"mrr_at_10"` (1/rank se rank ≤ 10, senão 0).
  - `run_retrieval_eval(retrievers: list[Retriever], questions: list[Question], chunks_by_id) -> list[RetrievalRun]`
    (só `answerable`, busca **sem filtro**, `k = 10`).
  - `render_retrieval_report(runs, comparison: Summary | None, n: int, split: str) -> str`.
  - Comando `b3tx eval-retrieval [--retrievers bm25,vector:<m>,hybrid:<m>] [--split test] [--chunks] [--questions]
    [--out-dir docs/resultados] [--check]`. Escreve `busca.md` e `busca.json`. A **comparação principal** é
    `hit_at_5` da primeira híbrida contra `bm25`, pareada. `--check` recalcula e sai com código 1 se algum número difere do
    `busca.json` publicado (é o que o CI roda).

- [ ] **Passo 1: Testes que falham:**

```python
def test_bootstrap_mean_of_constant_has_no_spread():
    s = bootstrap_mean([1.0] * 20, "x"); assert (s.value, s.ci_low, s.ci_high) == (1.0, 1.0, 1.0)
def test_paired_difference_uses_only_common_keys():
    assert paired_mean_difference({"a": 0, "b": 1}, {"a": 1, "c": 0}, "m").value == 1.0
def test_source_rank_matches_document_and_page_not_chunk(): ...  # outro trecho da mesma página conta; outra página não
def test_mrr_counts_zero_after_rank_10(): ...
def test_out_of_scope_questions_are_not_scored(): ...
def test_check_fails_when_published_numbers_differ(tmp_path): ...
```

- [ ] **Passo 2:** rodar e ver falhar. **Passo 3:** implementar. **Passo 4:** suíte e ruff verdes.
- [ ] **Passo 5: Commit** `feat: avaliação da busca com acerto nos 5 primeiros e MRR`.

---

### Tarefa 7: Resposta com citação

**Arquivos:**
- Criar: `src/b3tx/rag/answer.py`, `tests/rag/test_answer.py`
- Modificar: `src/b3tx/rag/cli.py` (comando `ask`)

**Interfaces:**
- Consome: `StructuredLLM`, `Retriever`, `SearchFilter`, `Chunk`, `COMPANIES`.
- Produz:
  - `NOT_FOUND = "Não encontrei essa informação nos documentos."`, `ANSWER_K = 5`.
  - `AnswerOut(BaseModel)`: `found: bool`, `answer: str` (`maxLength` 1200), `citations: list[int]`.
  - `Source(BaseModel)`: `n: int`, `chunk_id`, `filing_id`, `company_key`, `delivered: date`, `page: int`, `url`, `subject`.
  - `Answer(BaseModel)`: `question`, `text`, `found: bool`, `sources: list[Source]` (só as citadas), `retrieved: list[str]`,
    `invalid_citations: int`, `uncited: bool`, `model: str | None`.
  - `build_messages(question: str, chunks: list[Chunk]) -> list[dict]`: sistema em português com as regras (responder só com
    os trechos; citar `[n]` depois de cada afirmação; sem resposta nos trechos, `found=false`; **nunca recomendar compra ou
    venda**, mesmo se perguntado); usuário com os trechos numerados `[1]..[k]`, cada um com empresa, data, assunto e página.
  - `answer_question(llm, retriever, chunks_by_id, question: str, k: int = ANSWER_K, flt: SearchFilter | None = None,
    call_name: str = "answer") -> Answer`.
  - Comando `b3tx ask "pergunta" [--company TAESA] [--from AAAA-MM-DD] [--to AAAA-MM-DD] [--retriever] [--model]`,
    que imprime a resposta e as fontes com link.

- [ ] **Passo 1: Testes que falham** (com `FakeLLM` que conta chamadas):

```python
def test_no_hits_answers_not_found_without_calling_the_model(): ...   # filtro sem trecho -> NOT_FOUND, 0 chamadas
def test_citations_map_to_sources(): ...                              # citations [2] -> sources == [trecho 2], com url e página
def test_out_of_range_citation_is_dropped_and_counted(): ...          # [7] com 5 trechos -> invalid_citations == 1
def test_answer_without_valid_citation_becomes_not_found(): ...       # found=True e citations [] -> found False, uncited True, text NOT_FOUND
def test_prompt_forbids_investment_advice(): ...                      # "recomend" no sistema
def test_prompt_numbers_chunks_with_company_date_and_page(): ...
```

- [ ] **Passo 2:** rodar e ver falhar. **Passo 3:** implementar. **Passo 4:** suíte e ruff verdes.
- [ ] **Passo 5: Commit** `feat: resposta com citação obrigatória`.

---

### Tarefa 8: Juiz de fidelidade e marcações do Lucas

**Arquivos:**
- Criar: `src/b3tx/eval/judge.py`, `tests/eval/test_judge.py`
- Modificar: `src/b3tx/rag/cli.py` (comando `judge-template`)

**Interfaces:**
- Consome: `StructuredLLM`, `Answer`, `Chunk`, `bootstrap_mean`, `Summary`.
- Produz:
  - `JUDGE_MODEL = "mistral-small-3.2-24b-instruct-2506"`, `JUDGE_LABELS_PATH = Path("eval/gold/judge_labels.jsonl")`.
  - `Verdict(BaseModel)`: `faithful: bool`, `reason: str` (`maxLength` 300).
  - `judge_answer(llm, answer: Answer, chunks_by_id, call_name: str) -> Verdict | None` (`None` para resposta não encontrada).
    Fiel = toda afirmação da resposta está nos trechos citados; número diferente do trecho é infiel.
  - `answer_hash(answer: Answer) -> str` = sha256 de `text` + ids das fontes, 16 caracteres.
  - `JudgeLabel(BaseModel)`: `question_id`, `model`, `answer_hash`, `question`, `answer`, `sources: list[str]` (trechos
    citados, texto completo, para o Lucas ler), `faithful: bool | None`, `reviewed: bool`.
  - `write_judge_template(path, items: list[tuple[str, Answer]], n: int = 30, seed: int = 21, force=False)`: sorteia `n`
    respostas encontradas.
  - `load_judge_labels(path, allow_unreviewed=False) -> list[JudgeLabel]`.
  - `cohen_kappa(a: list[bool], b: list[bool]) -> float` (1.0 quando concordam sempre; 0.0 se a concordância esperada é 1).
  - `agreement(labels, verdicts: dict[tuple[str, str], tuple[str, Verdict]]) -> tuple[dict[str, Summary], int]`: chaves
    `(question_id, model)`, valor `(answer_hash, verdict)`; devolve `"accuracy"` e `"kappa"` com intervalo (bootstrap
    das marcações) e quantas marcações foram **ignoradas** porque o hash não bate mais.
  - Comando `b3tx judge-template [--model qwen3-14b] [--n 30] [--out] [--force]` (roda as respostas em `replay`).

- [ ] **Passo 1: Testes que falham:**

```python
def test_kappa_perfect_and_chance():
    assert cohen_kappa([True, False, True], [True, False, True]) == 1.0
    assert cohen_kappa([True, True, False, False], [True, False, True, False]) == 0.0
def test_not_found_answer_is_not_judged(): ...       # 0 chamadas ao modelo
def test_label_for_a_changed_answer_is_ignored_and_counted(): ...
def test_template_samples_only_found_answers_and_keeps_full_source_text(): ...
def test_judge_prompt_says_a_different_number_is_unfaithful(): ...
```

- [ ] **Passo 2:** rodar e ver falhar. **Passo 3:** implementar. **Passo 4:** suíte e ruff verdes.
- [ ] **Passo 5: Commit** `feat: juiz de fidelidade calibrado contra marcações à mão`.

---

### Tarefa 9: Avaliação das respostas, Langfuse e CI

**Arquivos:**
- Criar: `src/b3tx/eval/run_answers.py`, `src/b3tx/eval/langfuse_rag.py`, `tests/eval/test_run_answers.py`,
  `tests/eval/test_langfuse_rag.py`
- Modificar: `src/b3tx/rag/cli.py` (comando `eval-answers`; `eval-retrieval` ganha o envio ao Langfuse),
  `.github/workflows/ci.yml`, `pyproject.toml` (`langfuse>=3`, menor da lista do plano 1)

**Interfaces:**
- Consome: `answer_question`, `judge_answer`, `agreement`, `load_judge_labels`, `bootstrap_mean`, `paired_mean_difference`,
  `make_llm`, `make_retriever`, `RetrievalRun`.
- Produz:
  - `AnswerRun(BaseModel)`: `model: str`, `answers: dict[str, Answer]`, `verdicts: dict[str, Verdict]`.
  - `run_answer_eval(questions, answerers: list[StructuredLLM], judge: StructuredLLM | None, retriever, chunks_by_id) -> list[AnswerRun]`
    (nomes de chamada `answer:<model>:<qid>` e `judge:<model>:<qid>`; uma falha por pergunta é registrada, não derruba a rodada).
  - `answer_metrics(run, questions) -> dict[str, Summary]`: `"answered"` (encontradas entre as respondíveis), `"cites_source"`
    (entre as respondíveis encontradas, cita o documento e página da pergunta), `"faithful"` (veredito entre as julgadas),
    `"refuses_out_of_scope"` (fora do acervo com `found=False`).
  - Comando `b3tx eval-answers [--models qwen3-14b,openai/gpt-oss-20b] [--judge <JUDGE_MODEL>] [--no-judge]
    [--retriever] [--split test] [--out-dir docs/resultados] [--check] [--no-langfuse]`. Escreve `respostas.md` e
    `respostas.json`: concordância do juiz com o Lucas no topo, depois a tabela por modelo e a **comparação principal**
    `faithful` de `openai/gpt-oss-20b` menos `qwen3-14b`, pareada nas perguntas julgadas nos dois.
  - `push_experiments(client, dataset: str, items: dict[str, dict], expected: dict[str, object],
    runs: dict[str, dict[str, tuple[object, dict[str, float]]]]) -> None` (cria o dataset se não existir, um item por id,
    um experimento por rodada com as notas por item; mesmo padrão `run_experiment` do plano 1).
  - CI: depois do `pytest`, `uv run b3tx eval-retrieval --check` e `uv run b3tx eval-answers --check --no-langfuse`, em `replay`.

- [ ] **Passo 1: Testes que falham:** métricas certas num caso montado à mão (2 respondíveis, 1 fora do acervo, 1 julgada
  infiel); `--no-judge` não chama o juiz; falha de uma pergunta vira registro e a rodada segue; `push_experiments` com
  cliente falso cria dataset, itens e um experimento por rodada; `--check` de `eval-answers` falha com número diferente.
- [ ] **Passo 2:** rodar e ver falhar. **Passo 3:** implementar. **Passo 4:** suíte e ruff verdes; `uv lock` depois do `pyproject.toml`.
- [ ] **Passo 5: Commit** `feat: avaliação das respostas, envio ao Langfuse e conferência no CI`.

---

### Tarefa 10: Rodada real (com o Lucas)

Nada de código novo aqui; cada parada para o Lucas está marcada **(Lucas)**. Tudo com `LLM_CACHE_MODE=record`.

- [ ] **Passo 1: Retrato e modelo multilíngue.** `b3tx chunks` em 600, 900 e 1.200 caracteres (`--out data/chunks-<n>.jsonl.gz`)
  e o de 900 em `snapshot/`. Baixar o multilíngue: `lms get text-embedding-bge-m3` (se não existir, o primeiro modelo
  de embeddings multilíngue da busca do `lms get`; registrar a escolha como decisão). `b3tx embed` de cada modelo para cada
  tamanho, um modelo carregado por vez.
- [ ] **Passo 2: Perguntas.** Carregar `qwen3-14b`; `b3tx questions-template --chunks snapshot/chunks.jsonl.gz`.
  **(Lucas)** revisar as 110 perguntas (~1 h 30; ou pedir pré-revisão, que o relatório declara): corrigir a pergunta ou a
  resposta de referência, excluir as ruins com `note`, marcar `reviewed`. Perguntas e respostas ligadas à página, não ao
  trecho, então mudar o tamanho do trecho não invalida a revisão.
- [ ] **Passo 3: Ajuste só no `dev`.** `eval-retrieval --split dev` para os três tamanhos e os dois modelos de embeddings.
  Escolher tamanho e modelo pelo `hit_at_5` da híbrida no `dev`; refazer `snapshot/` com o vencedor, apagar os vetores do
  perdedor no `snapshot/` e ajustar o padrão de `EMBED_MODEL`. Registrar a tabela do `dev` no diário (é exploração, não resultado).
- [ ] **Passo 4: Busca no `test`.** `b3tx eval-retrieval` (padrão `--split test`). Conferir `snapshot/` ≤ 15 MB.
- [ ] **Passo 5: Respostas.** Com `qwen3-14b` carregado: `eval-answers --models qwen3-14b --no-judge`; trocar para
  `openai/gpt-oss-20b`: `eval-answers --models openai/gpt-oss-20b --no-judge`. `b3tx judge-template`.
  **(Lucas)** marcar 30 respostas como fiéis ou não (~1 h).
- [ ] **Passo 6: Juiz e relatório.** Carregar o juiz; `b3tx eval-answers` (respostas vêm gravadas, o juiz roda ao vivo).
  Se a concordância (kappa) ficar abaixo de 0,6, ajustar o prompt do juiz **só olhando as 30 marcações** e rodar de novo;
  registrar quantas rodadas foram.
- [ ] **Passo 7: Langfuse (Lucas, opcional).** Conta gratuita no Langfuse Cloud; chaves em variáveis de ambiente do usuário
  no Windows (**nunca em arquivo**). Rodar `eval-retrieval` e `eval-answers` sem `--no-langfuse` e tirar print dos
  experimentos para o README.
- [ ] **Passo 8: Conferência e commit.** `LLM_CACHE_MODE=replay uv run b3tx eval-retrieval --check` e
  `eval-answers --check` verdes; conferir o diff (nada sensível; textos são de documentos públicos); commit
  `feat: retrato, perguntas revisadas e resultados da busca e das respostas`.
- [ ] **Passo 9: Diário 05** (`docs/diario/05-busca-e-respostas.md`) com os números do `test`, o ajuste no `dev`, a
  concordância do juiz e o que deu errado; commit `docs: diário 05, busca e respostas`.

## Trabalho do Lucas neste plano

Revisar 110 perguntas (~1 h 30), marcar 30 respostas para o juiz (~1 h), criar a conta do Langfuse (opcional, ~10 min).
