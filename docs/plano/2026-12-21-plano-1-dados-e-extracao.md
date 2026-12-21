# Plano 1 · Dados e extração de eventos

> **Para agentes:** SUB-SKILL OBRIGATÓRIA: use superpowers:subagent-driven-development (recomendado) ou superpowers:executing-plans
> para executar este plano tarefa por tarefa. Os passos usam caixas (`- [ ]`) para acompanhamento.

**Objetivo:** baixar os documentos da CVM das três transmissoras (2019 em diante), extrair os eventos com LLM local em duas
etapas e esquema por tipo, calcular o spread da dívida contra a NTN-B e medir a extração contra um gabarito, com intervalo de confiança.

**Arquitetura:** pacote Python `b3tx` com módulos pequenos (CVM, PDF, armazenamento DuckDB, cliente LLM com gravação e
repetição, esquemas, pipeline, Tesouro, spread, avaliação) e uma linha de comando `b3tx`. Toda chamada de LLM passa por um
cliente injetável, então os testes nunca tocam rede nem modelo.

**Stack:** Python 3.11+, `uv`, `httpx`, `pydantic` v2, `langchain-openai` + `langchain-core`, `langfuse` (opcional),
`duckdb`, `pymupdf`, `pytest`, `ruff`.

**Design:** [`docs/design/2026-12-21-design.md`](../design/2026-12-21-design.md). Contexto: [`docs/diario/`](../diario/).
Os planos 2 (busca e respostas) e 3 (tela, demonstração, MCP, README) vêm depois deste.

## Restrições globais

- Repositório **público**: nenhuma chave, `.env`, caminho de máquina ou dado privado em código, teste, gravação ou commit.
  A trava `.git/hooks/pre-commit` recusa padrões conhecidos; conferir o diff antes de cada commit mesmo assim.
- Código, nomes e mensagens de log em **inglês**; documentação em **português**.
- Nenhum teste acessa rede, LM Studio ou Langfuse. Rede só nos comandos da linha de comando.
- Versões travadas (`uv lock`); Python `>=3.11`.
- Empresas por `Codigo_CVM`: **Taesa 20257**, **ISA Energia 18376**, **Alupar 21490**.
- Período: **2019 até o ano corrente**.
- Categorias do índice IPE: `Fato Relevante` e `Comunicado ao Mercado`; dos comunicados, fora o `Tipo` que começa com
  `Apresentações a analistas`.
- Modelo principal: **`qwen3-14b`**; comparativo: **`openai/gpt-oss-20b`**. Endpoint padrão `http://127.0.0.1:1234/v1`. Temperatura 0.
- Um modelo carregado por vez na placa de 16 GB.
- Dados baixados ficam em `data/` (fora do git). Gabarito e resultados ficam versionados em `eval/` e `docs/resultados/`.
- Commits pequenos, mensagem em português no formato `tipo: o que mudou`, terminando com a linha
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Foco da revisão

Entradas que o design implica, nenhum teste óbvio cobre e mais provavelmente quebram o uso real (cada uma ganhou teste na tarefa dona):

1. **Documento reapresentado** (`Versao` > 1 no índice da CVM): deve contar uma vez, a versão mais nova. → Tarefa 2.
2. **Download que não é PDF** (página de erro HTML, arquivo vazio, zip): marcado como falha, sem derrubar o lote. → Tarefa 3.
3. **Número e data no formato brasileiro na saída do modelo** (`"6,4986%"`, `0.064986`, `"15 de outubro de 2024"`):
   normalizados para `6.4986` e `2024-10-15`. → Tarefa 5.
4. **Trecho de evidência que não existe no documento** (o modelo inventa a citação): evento marcado `evidence_ok=False`, não descartado em silêncio. → Tarefa 6.
5. **Gravação ausente no modo `replay`**: erro claro com o nome da chamada, nunca uma tentativa de rede. → Tarefa 4.

---

### Tarefa 1: Esqueleto do projeto, configuração, empresas e CI

**Arquivos:**
- Criar: `pyproject.toml`, `src/b3tx/__init__.py`, `src/b3tx/config.py`, `src/b3tx/companies.py`, `tests/test_config.py`,
  `.github/workflows/ci.yml`, `.env.example`

**Interfaces:**
- Produz: `Settings` (dataclass congelada) com `lmstudio_url: str`, `model: str`, `llm_cache_mode: Literal["off","record","replay"]`,
  `llm_cache_dir: Path`, `data_dir: Path`, `langfuse_enabled: bool`; `load_settings(env: Mapping[str,str] | None = None) -> Settings`.
- Produz: `Company` (dataclass: `key: str`, `cvm_code: str`, `name: str`); `COMPANIES: dict[str, Company]` com as chaves `"TAESA"`, `"ISA"`, `"ALUPAR"`.

- [ ] **Passo 1: Teste que falha**

```python
def test_defaults_without_env():
    s = load_settings({})
    assert s.lmstudio_url == "http://127.0.0.1:1234/v1"
    assert s.model == "qwen3-14b"
    assert s.llm_cache_mode == "off"
    assert s.data_dir == Path("data")
    assert s.llm_cache_dir == Path("eval/llm_cache")
    assert s.langfuse_enabled is False

def test_langfuse_enabled_only_with_both_keys():
    assert load_settings({"LANGFUSE_PUBLIC_KEY": "x"}).langfuse_enabled is False
    assert load_settings({"LANGFUSE_PUBLIC_KEY": "x", "LANGFUSE_SECRET_KEY": "y"}).langfuse_enabled is True

def test_invalid_cache_mode_raises():
    with pytest.raises(ValueError, match="LLM_CACHE_MODE"):
        load_settings({"LLM_CACHE_MODE": "sometimes"})

def test_companies_by_cvm_code():
    assert {c.cvm_code for c in COMPANIES.values()} == {"20257", "18376", "21490"}
```

- [ ] **Passo 2:** `uv run pytest tests/test_config.py -v` → FALHA (módulo não existe).
- [ ] **Passo 3: Implementar.** `pyproject.toml` com layout `src/`, script `b3tx = "b3tx.cli:main"`, dependências da stack,
  `ruff` e `pytest` em grupo de desenvolvimento; `uv lock`. Variáveis lidas: `LMSTUDIO_URL`, `LLM_MODEL`, `LLM_CACHE_MODE`,
  `LLM_CACHE_DIR`, `DATA_DIR`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST`. `.env.example` lista todas, sem valores.
  CI: Ubuntu, `uv sync`, `uv run ruff check`, `uv run pytest` com `LLM_CACHE_MODE=replay`.
- [ ] **Passo 4:** `uv run pytest -v && uv run ruff check` → PASSA.
- [ ] **Passo 5: Commit** `chore: esqueleto do pacote b3tx, configuração e CI`.

---

### Tarefa 2: Índice de documentos da CVM

**Arquivos:**
- Criar: `src/b3tx/cvm/__init__.py`, `src/b3tx/cvm/index.py`, `tests/cvm/test_index.py`, `tests/fixtures/ipe_sample.csv`

**Interfaces:**
- Consome: `COMPANIES`.
- Produz: `Filing` (modelo Pydantic: `protocol: str`, `version: int`, `cvm_code: str`, `company_key: str`, `category: str`,
  `type: str`, `subject: str`, `reference_date: date | None`, `delivered: date`, `url: str`); `Filing.id` = `f"{protocol}-v{version}"`.
- Produz: `index_url(year: int) -> str`; `download_index(year: int, dest: Path, client: httpx.Client) -> Path` (baixa o zip,
  extrai o CSV, devolve o caminho; reaproveita se já existir);
  `load_filings(csv_paths: Iterable[Path], companies: Mapping[str, Company]) -> list[Filing]`.

- [ ] **Passo 1: Testes que falham.** O fixture `ipe_sample.csv` (latin-1, `;`, cabeçalho igual ao real da CVM) tem 8 linhas:
  um fato relevante da Taesa; um comunicado "Outros Comunicados Não Considerados Fatos Relevantes" da ISA; um comunicado
  "Apresentações a analistas/agentes do mercado" da Alupar; uma assembleia da Taesa; um fato relevante de outra empresa;
  o mesmo protocolo da Alupar em `Versao` 1 e 2; e um fato relevante da Alupar com acentos no assunto.

```python
def test_keeps_only_target_companies_and_categories(sample_csv):
    fs = load_filings([sample_csv], COMPANIES)
    assert {f.company_key for f in fs} == {"TAESA", "ISA", "ALUPAR"}
    assert all(f.category in ("Fato Relevante", "Comunicado ao Mercado") for f in fs)
    assert not any(f.type.startswith("Apresentações a analistas") for f in fs)

def test_redelivered_filing_keeps_latest_version(sample_csv):
    fs = [f for f in load_filings([sample_csv], COMPANIES) if f.protocol == "<protocolo duplicado do fixture>"]
    assert [f.version for f in fs] == [2]

def test_reads_latin1_accents(sample_csv):
    assert any("ç" in f.subject or "ã" in f.subject for f in load_filings([sample_csv], COMPANIES))

def test_index_url():
    assert index_url(2024) == "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_2024.zip"
```

- [ ] **Passo 2:** `uv run pytest tests/cvm/test_index.py -v` → FALHA.
- [ ] **Passo 3: Implementar** com `csv.DictReader(encoding="latin-1", delimiter=";")`; datas da CVM em `AAAA-MM-DD`;
  `Codigo_CVM` comparado como texto sem zeros à esquerda.
- [ ] **Passo 4:** testes → PASSA.
- [ ] **Passo 5: Commit** `feat: leitura do índice de documentos da CVM`.

---

### Tarefa 3: Download dos documentos e texto por página

**Arquivos:**
- Criar: `src/b3tx/cvm/documents.py`, `src/b3tx/pdf.py`, `tests/cvm/test_documents.py`, `tests/test_pdf.py`

**Interfaces:**
- Consome: `Filing`.
- Produz: `DownloadResult` (`filing_id: str`, `path: Path | None`, `ok: bool`, `error: str | None`);
  `download_document(filing: Filing, dest_dir: Path, client: httpx.Client) -> DownloadResult` (arquivo `dest_dir/<filing.id>.pdf`;
  reaproveita se existir; 3 tentativas; envia `User-Agent: b3-transmissao-rag`).
- Produz: `extract_pages(pdf_path: Path) -> list[str]` (uma string por página, ordem de leitura, `pymupdf` com `sort=True`).

- [ ] **Passo 1: Testes que falham** (rede simulada com `httpx.MockTransport`; PDF criado no teste com `pymupdf`):

```python
def test_downloads_pdf_once(tmp_path, pdf_bytes):
    calls = []
    client = mock_client(lambda req: calls.append(req) or httpx.Response(200, content=pdf_bytes))
    r1 = download_document(FILING, tmp_path, client); r2 = download_document(FILING, tmp_path, client)
    assert r1.ok and r2.ok and len(calls) == 1

def test_html_error_page_is_failure_not_crash(tmp_path):
    client = mock_client(lambda req: httpx.Response(200, content=b"<html>erro</html>"))
    r = download_document(FILING, tmp_path, client)
    assert r.ok is False and "not a PDF" in r.error and not (tmp_path / f"{FILING.id}.pdf").exists()

def test_empty_body_is_failure(tmp_path): ...   # Response(200, content=b"") → ok False

def test_extract_pages_keeps_page_order(tmp_path):
    path = make_pdf(tmp_path, ["primeira página", "segunda página"])
    assert [p.strip() for p in extract_pages(path)] == ["primeira página", "segunda página"]
```

- [ ] **Passo 2:** testes → FALHA.
- [ ] **Passo 3: Implementar.** PDF válido = corpo começa com `%PDF`.
- [ ] **Passo 4:** testes → PASSA.
- [ ] **Passo 5: Commit** `feat: download dos documentos da CVM e texto por página`.

---

### Tarefa 4: Cliente LLM com gravação e repetição

**Arquivos:**
- Criar: `src/b3tx/llm/__init__.py`, `src/b3tx/llm/cache.py`, `src/b3tx/llm/client.py`, `tests/llm/test_cache.py`, `tests/llm/test_client.py`

**Interfaces:**
- Consome: `Settings`.
- Produz: `cache_key(model: str, temperature: float, messages: list[dict], schema: dict) -> str` (sha256 do JSON canônico,
  `sort_keys=True`, `ensure_ascii=False`); `CacheMiss(Exception)`;
  `LLMCache(dir: Path, mode: Literal["off","record","replay"])` com `get_or_call(name: str, key: str, call: Callable[[], dict]) -> dict`.
  Arquivo: `dir/<name>.<key[:16]>.json` contendo `{"name", "key", "response"}`.
- Produz: `StructuredLLM` (protocolo): `__call__(name: str, messages: list[dict], schema: type[BaseModel]) -> BaseModel`;
  `make_llm(settings: Settings, model: str | None = None) -> StructuredLLM` (LangChain `ChatOpenAI(base_url=..., api_key="lm-studio",
  temperature=0).with_structured_output(schema, method="json_schema")`, passando pelo `LLMCache`; com Langfuse habilitado,
  anexa o `CallbackHandler` do Langfuse).

- [ ] **Passo 1: Testes que falham**

```python
def test_key_changes_with_any_input():
    base = cache_key("m", 0, [{"role": "user", "content": "a"}], {"type": "object"})
    assert base != cache_key("m", 0, [{"role": "user", "content": "b"}], {"type": "object"})
    assert base != cache_key("m", 0, [{"role": "user", "content": "a"}], {"type": "string"})
    assert base != cache_key("n", 0, [{"role": "user", "content": "a"}], {"type": "object"})

def test_record_then_replay(tmp_path):
    LLMCache(tmp_path, "record").get_or_call("extract", "k" * 64, lambda: {"x": 1})
    assert LLMCache(tmp_path, "replay").get_or_call("extract", "k" * 64, lambda: pytest.fail("called")) == {"x": 1}

def test_replay_miss_names_the_call_and_never_calls(tmp_path):
    with pytest.raises(CacheMiss, match="classify"):
        LLMCache(tmp_path, "replay").get_or_call("classify", "z" * 64, lambda: pytest.fail("network"))

def test_off_mode_writes_nothing(tmp_path):
    LLMCache(tmp_path, "off").get_or_call("extract", "k" * 64, lambda: {"x": 1})
    assert list(tmp_path.iterdir()) == []

def test_client_validates_replayed_response(tmp_path): ...  # gravação feita à mão → make_llm em replay devolve o modelo Pydantic
```

- [ ] **Passo 2:** testes → FALHA.
- [ ] **Passo 3: Implementar.** No cliente, a chave usa `schema.model_json_schema()`; a resposta gravada é o `model_dump(mode="json")`
  e a repetição valida com `schema.model_validate`. O arquivo gravado nunca contém a URL, chaves ou cabeçalhos.
- [ ] **Passo 4:** testes → PASSA.
- [ ] **Passo 5: Commit** `feat: cliente LLM com gravação e repetição das respostas`.

---

### Tarefa 5: Esquemas de evento (v2 por tipo e v1 do teste)

**Arquivos:**
- Criar: `src/b3tx/extract/__init__.py`, `src/b3tx/extract/schemas.py`, `src/b3tx/extract/schema_v1.py`, `src/b3tx/extract/normalize.py`,
  `tests/extract/test_schemas.py`

**Interfaces:**
- Produz: `EventType` (enum de texto): `debt_issuance`, `auction_won`, `operation_start`, `license`, `share_offering`,
  `dividend_policy`, `buyback`, `management_change`, `reorganization`, `other`.
- Produz: `EventMention` (`type: EventType`, `quote: str`, `page: int`) e `DocumentEvents` (`events: list[EventMention]`), resposta da etapa 1.
- Produz: `DebtSeries` (`indexer: Literal["IPCA","CDI","fixed"]`, `spread_pct: float | None`, `fixed_rate_pct: float | None`,
  `maturity: date | None`, `amount_brl: float | None`, `incentivized: bool | None`);
  `DebtIssuance` (`type: Literal["debt_issuance"]`, `issue_number: int | None`, `bookbuilding_date: date | None`, `series: list[DebtSeries]`);
  `AuctionWon` (`type: Literal["auction_won"]`, `auction: str | None`, `lot: str | None`, `annual_revenue_brl: float | None`,
  `discount_pct: float | None`, `capex_brl: float | None`); `GenericEvent` (`type` = os demais tipos, `event_date: date | None`, `summary: str`);
  `EventDetails = Annotated[DebtIssuance | AuctionWon | GenericEvent, Field(discriminator="type")]`;
  `details_schema(t: EventType) -> type[BaseModel]`.
- Produz: `EventV1` em `schema_v1.py`: cópia fiel do esquema plano usado no experimento 01 (para a comparação v1 × v2), e
  `v1_to_v2(e: EventV1) -> tuple[EventType, EventDetails, int]`: converte para o formato v2 e devolve quantos campos de dívida
  (`indexador`, `spread_aa_pct`, `taxa_fixa_aa_pct`) vieram preenchidos num evento que não é de dívida (contam como inventados).
  Mapa de tipos: `emissao_divida→debt_issuance` (uma série com indexador, spread e taxa), `leilao_ganho→auction_won`,
  `provento→dividend_policy`, `oferta_acoes→share_offering`, `entrada_operacao→operation_start`, `licenca→license`,
  `mudanca_gestao→management_change`, `reorganizacao→reorganization`, `recompra→buyback`, `outro→other`.
- Produz: `parse_pct(v) -> float | None` e `parse_date_pt(v) -> date | None` em `normalize.py`, usados como validadores `mode="before"`.
- Todos os modelos com `extra="forbid"`: um `GenericEvent` não aceita campo de dívida.

- [ ] **Passo 1: Testes que falham**

```python
@pytest.mark.parametrize("raw,expected", [("6,4986%", 6.4986), ("6.4986", 6.4986), (6.4986, 6.4986), (0.064986, 6.4986), (None, None)])
def test_parse_pct(raw, expected): assert parse_pct(raw) == pytest.approx(expected) if expected else parse_pct(raw) is None

@pytest.mark.parametrize("raw,expected", [("15 de outubro de 2024", date(2024,10,15)), ("2024-10-15", date(2024,10,15)),
                                          ("15/10/2024", date(2024,10,15)), ("", None)])
def test_parse_date_pt(raw, expected): assert parse_date_pt(raw) == expected

def test_generic_event_rejects_debt_fields():
    with pytest.raises(ValidationError):
        GenericEvent.model_validate({"type": "dividend_policy", "summary": "x", "event_date": None, "indexer": "CDI"})

def test_debt_issuance_with_two_series():
    d = DebtIssuance.model_validate({"type": "debt_issuance", "issue_number": 15, "bookbuilding_date": "2024-04-16",
        "series": [{"indexer": "CDI", "spread_pct": "0,63%", "fixed_rate_pct": None, "maturity": None, "amount_brl": None, "incentivized": False},
                   {"indexer": "IPCA", "spread_pct": 5.8438, "fixed_rate_pct": None, "maturity": None, "amount_brl": None, "incentivized": True}]})
    assert [s.spread_pct for s in d.series] == [0.63, 5.8438]

def test_v1_non_debt_event_with_indexer_counts_invented_fields():
    t, details, invented = v1_to_v2(EventV1(tipo="provento", data_evento="2024-05-08", resumo="x", valor_brl=None,
                                            indexador="CDI", spread_aa_pct=None, taxa_fixa_aa_pct=None))
    assert t == EventType.dividend_policy and invented == 1
```

  Regra do `parse_pct`: valor numérico entre 0 e 1 (exclusive) é fração e vira porcentagem; texto aceita vírgula decimal e `%`.
- [ ] **Passo 2:** testes → FALHA.
- [ ] **Passo 3: Implementar.**
- [ ] **Passo 4:** testes → PASSA.
- [ ] **Passo 5: Commit** `feat: esquemas de evento por tipo e normalização de número e data`.

---

### Tarefa 6: Pipeline de extração em duas etapas

**Arquivos:**
- Criar: `src/b3tx/extract/prompts.py`, `src/b3tx/extract/pipeline.py`, `tests/extract/test_pipeline.py`

**Interfaces:**
- Consome: `StructuredLLM`, `DocumentEvents`, `details_schema`, `Filing`.
- Produz: `ExtractedEvent` (`filing_id: str`, `company_key: str`, `index: int`, `mention: EventMention`, `details: EventDetails`,
  `evidence_ok: bool`, `model: str`, `schema_version: Literal["v1","v2"]`, `invented_extra: int = 0` (só o v1 preenche, via `v1_to_v2`));
  `extract_document(filing: Filing, pages: list[str], llm: StructuredLLM, model: str) -> list[ExtractedEvent]`;
  `extract_document_v1(filing, pages, llm, model) -> list[ExtractedEvent]` (uma chamada, esquema `EventV1`, um evento, para a comparação).
- Nomes de chamada no cache: `"classify:<filing.id>"` e `"details:<filing.id>:<index>"`.

- [ ] **Passo 1: Testes que falham** (com um `FakeLLM` que devolve respostas fixas por nome de chamada e registra as chamadas):

```python
def test_one_document_many_events():
    llm = FakeLLM({"classify:F1": DocumentEvents(events=[mention("auction_won", "lote 15"), mention("auction_won", "projeto no Peru")]),
                   "details:F1:0": auction(lot="15"), "details:F1:1": auction(lot="Peru-1")})
    evs = extract_document(filing("F1"), ["...lote 15 ... projeto no Peru ..."], llm, "qwen3-14b")
    assert [e.details.lot for e in evs] == ["15", "Peru-1"] and [e.index for e in evs] == [0, 1]

def test_details_call_uses_schema_of_the_classified_type():
    llm = FakeLLM({"classify:F2": DocumentEvents(events=[mention("debt_issuance", "15ª emissão")]), "details:F2:0": debt()})
    extract_document(filing("F2"), ["15ª emissão"], llm, "qwen3-14b")
    assert llm.schemas["details:F2:0"] is DebtIssuance

def test_invented_quote_is_flagged_not_dropped():
    llm = FakeLLM({"classify:F3": DocumentEvents(events=[mention("buyback", "frase que não está no texto")]), "details:F3:0": generic("buyback")})
    [ev] = extract_document(filing("F3"), ["programa de recompra aprovado"], llm, "qwen3-14b")
    assert ev.evidence_ok is False

def test_no_events_returns_empty_list(): ...   # classify devolve lista vazia → [] e nenhuma chamada de details
```

  Conferência da evidência: o trecho, com espaços normalizados e sem diferença de maiúsculas, aparece no texto da página indicada
  ou, se a página estiver errada, em qualquer página.
- [ ] **Passo 2:** testes → FALHA.
- [ ] **Passo 3: Implementar.** Prompts em `prompts.py`, em português: o de classificação lista os tipos com uma linha de
  definição cada e diz explicitamente que "oferta pública de debêntures" é `debt_issuance`, não `share_offering`, e que o
  trecho precisa ser cópia literal; o de detalhes recebe o texto e o trecho do evento e manda usar `null` quando o dado não estiver no texto.
- [ ] **Passo 4:** testes → PASSA.
- [ ] **Passo 5: Commit** `feat: extração de eventos em duas etapas com conferência da evidência`.

---

### Tarefa 7: Armazenamento e linha de comando da ingestão

**Arquivos:**
- Criar: `src/b3tx/store.py`, `src/b3tx/cli.py`, `tests/test_store.py`, `tests/test_cli.py`

**Interfaces:**
- Consome: Tarefas 2, 3, 4 e 6.
- Produz: `Store(path: Path)` sobre DuckDB, com `upsert_filings(list[Filing])`, `save_pages(filing_id: str, pages: list[str])`,
  `save_events(list[ExtractedEvent])` (substitui os eventos do mesmo `filing_id` + `model` + `schema_version`),
  `filings() -> list[Filing]`, `pages(filing_id) -> list[str]`, `events(model: str | None = None, schema_version: str = "v2") -> list[ExtractedEvent]`,
  `download_failures() -> list[DownloadResult]`.
- Produz: comandos `b3tx fetch-index --years 2019-2026`, `b3tx fetch-docs`, `b3tx extract [--model M] [--schema v1|v2] [--only ID ...]`.
  Banco em `<data_dir>/b3tx.duckdb`. `fetch-docs` espera 1 s entre downloads e termina com o resumo `downloaded=N failed=M`.

- [ ] **Passo 1: Testes que falham**

```python
def test_events_roundtrip(tmp_path):
    st = Store(tmp_path / "t.duckdb"); st.save_events([EV_DEBT, EV_AUCTION])
    assert Store(tmp_path / "t.duckdb").events(model="qwen3-14b") == [EV_DEBT, EV_AUCTION]

def test_save_events_replaces_same_filing_model_schema(tmp_path): ...  # salvar 2 vezes → sem duplicata

def test_extract_command_in_replay_mode(tmp_path, monkeypatch, replay_cache_dir):
    # banco com 1 filing e páginas; gravações de classify/details prontas em replay_cache_dir
    monkeypatch.setenv("LLM_CACHE_MODE", "replay"); ...
    assert main(["extract", "--only", "F1"]) == 0 and len(Store(...).events()) == 2
```

- [ ] **Passo 2:** testes → FALHA.
- [ ] **Passo 3: Implementar** com `argparse` e subcomandos; eventos guardados como JSON numa coluna.
- [ ] **Passo 4:** testes → PASSA.
- [ ] **Passo 5: Commit** `feat: armazenamento em DuckDB e comandos de ingestão e extração`.

---

### Tarefa 8: Tesouro IPCA+ e spread da dívida

**Arquivos:**
- Criar: `src/b3tx/treasury.py`, `src/b3tx/spread.py`, `tests/test_treasury.py`, `tests/test_spread.py`, `tests/fixtures/tesouro_sample.csv`

**Interfaces:**
- Produz: `TREASURY_URL` (o CSV `PrecoTaxaTesouroDireto.csv` do Tesouro Transparente); `NtnbQuote` (`base_date: date`, `maturity: date`,
  `rate_pct: float`, `title: str`); `load_ntnb(csv_path: Path) -> list[NtnbQuote]` (colunas `Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha`,
  datas `dd/mm/aaaa`, vírgula decimal; só `Tesouro IPCA+ com Juros Semestrais` e `Tesouro IPCA+`);
  `nearest_ntnb(quotes, on: date, maturity: date | None) -> tuple[NtnbQuote, bool] | None` (o `bool` diz se foi aproximado).
- Produz: `SpreadPoint` (`filing_id`, `company_key`, `issue_number`, `series_index: int`, `ref_date: date`, `ref_date_is_fallback: bool`,
  `indexer`, `debt_rate_pct: float`, `ntnb_rate_pct: float | None`, `spread_over_ntnb_pct: float | None`, `ntnb_maturity: date | None`,
  `approximated: bool`, `incentivized: bool | None`, `verified: bool`);
  `debt_spreads(events: list[ExtractedEvent], filings: dict[str, Filing], quotes, reviews: dict[tuple[str, int, int], DebtReview] | None = None) -> list[SpreadPoint]`.
- Produz: `DebtReview` (`filing_id`, `event_index: int`, `series_index: int`, `verified: bool`, `corrected: DebtSeries | None`);
  `load_debt_reviews(path: Path) -> dict[tuple[str, int, int], DebtReview]` lendo `eval/gold/debt_review.jsonl`. A série corrigida
  substitui a extraída; `verified` vai para o ponto. Sem revisão, `verified=False`.
- Comando: `b3tx fetch-treasury`, `b3tx debt-review-template` (escreve `eval/gold/debt_review.jsonl` com todas as séries, `verified: false`)
  e `b3tx spreads` (escreve `docs/resultados/spreads.csv`).

- [ ] **Passo 1: Testes que falham**

```python
def test_ipca_series_spread_over_ntnb():
    [p] = debt_spreads([debt_event(bookbuilding=date(2024,10,15), series=[ipca(6.4986, maturity=date(2034,10,15))])], FILINGS,
                       [q(date(2024,10,15), date(2035,5,15), 6.50), q(date(2024,10,15), date(2029,5,15), 6.70)])
    assert p.ntnb_maturity == date(2035,5,15) and p.spread_over_ntnb_pct == pytest.approx(-0.0014)

def test_cdi_series_has_no_ntnb_spread():
    [p] = debt_spreads([debt_event(series=[cdi(0.63)])], FILINGS, QUOTES)
    assert p.indexer == "CDI" and p.spread_over_ntnb_pct is None and p.debt_rate_pct == 0.63

def test_missing_bookbuilding_date_uses_delivery_date_and_flags_it(): ...  # ref_date == filing.delivered, ref_date_is_fallback True

def test_no_quote_on_that_day_uses_previous_business_day(): ...   # base_date mais recente <= on; sem nenhuma → ntnb None

def test_without_series_maturity_uses_ten_years_and_flags_approximation(): ...

def test_review_correction_replaces_extracted_series_and_marks_verified():
    review = DebtReview(filing_id="F1", event_index=0, series_index=0, verified=True, corrected=ipca(6.50, maturity=date(2034,10,15)))
    [p] = debt_spreads([debt_event(series=[ipca(9.99)])], FILINGS, QUOTES, {("F1", 0, 0): review})
    assert p.debt_rate_pct == 6.50 and p.verified is True
```

  Regra de escolha: entre as cotações da data-base mais recente que não passe de `on`, o vencimento mais próximo do da
  série; sem vencimento na série, o mais próximo de `on + 10 anos`, com `approximated=True`. Preferência por
  `Tesouro IPCA+ com Juros Semestrais` em caso de empate.
- [ ] **Passo 2:** testes → FALHA.
- [ ] **Passo 3: Implementar.**
- [ ] **Passo 4:** testes → PASSA.
- [ ] **Passo 5: Commit** `feat: taxas do Tesouro IPCA+ e spread da dívida das transmissoras`.

---

### Tarefa 9: Gabarito da extração

**Arquivos:**
- Criar: `src/b3tx/eval/__init__.py`, `src/b3tx/eval/gold.py`, `tests/eval/test_gold.py`, `eval/gold/README.md`

**Interfaces:**
- Consome: `Store`, `ExtractedEvent`, `EventDetails`.
- Produz: `GoldDocument` (`filing_id: str`, `reviewed: bool`, `events: list[GoldEvent]`), `GoldEvent` (`type: EventType`, `details: EventDetails`);
  `select_gold_sample(filings: list[Filing], n: int = 40, seed: int = 21) -> list[Filing]` (estratificado: metade fatos relevantes,
  metade comunicados; dentro de cada metade, proporcional por empresa; garante pelo menos 8 documentos cujo assunto fala de debênture e 4 de leilão);
  `write_gold_template(sample, events_by_filing, path: Path)` (JSONL pré-preenchido com a saída do modelo, `reviewed: false`);
  `load_gold(path: Path) -> list[GoldDocument]` (falha se houver documento com `reviewed: false`, a menos que `allow_unreviewed=True`).
- Comando: `b3tx gold-template` escreve `eval/gold/extraction.jsonl`. O `README.md` da pasta explica ao Lucas como revisar:
  corrigir cada evento, apagar evento inventado, acrescentar o que faltou, mudar `reviewed` para `true`.

- [ ] **Passo 1: Testes que falham**

```python
def test_sample_is_deterministic_and_stratified():
    a, b = select_gold_sample(FILINGS_200, seed=21), select_gold_sample(FILINGS_200, seed=21)
    assert [f.id for f in a] == [f.id for f in b] and len(a) == 40
    assert sum(f.category == "Fato Relevante" for f in a) == 20
    assert sum("debênture" in f.subject.lower() for f in a) >= 8

def test_load_gold_refuses_unreviewed(tmp_path): ...   # ValueError citando o filing_id não revisado

def test_template_roundtrip(tmp_path): ...             # write_gold_template → load_gold(allow_unreviewed=True) preserva os eventos
```

- [ ] **Passo 2:** testes → FALHA.
- [ ] **Passo 3: Implementar.**
- [ ] **Passo 4:** testes → PASSA.
- [ ] **Passo 5: Commit** `feat: amostra e modelo do gabarito da extração`.

---

### Tarefa 10: Pontuação da extração com intervalo de confiança

**Arquivos:**
- Criar: `src/b3tx/eval/scoring.py`, `tests/eval/test_scoring.py`

**Interfaces:**
- Consome: `GoldDocument`, `ExtractedEvent`.
- Produz: `match_events(pred: list[ExtractedEvent], gold: list[GoldEvent]) -> list[tuple[ExtractedEvent | None, GoldEvent | None]]`;
  `DocScore` (`filing_id`, `type_correct: int`, `type_total: int`, `fields_correct: int`, `fields_total: int`, `invented_fields: int`,
  `predicted_fields: int`, `missed_events: int`, `extra_events: int`); `score_document(pred, gold_doc) -> DocScore`;
  `Summary` (`metric: str`, `value: float`, `ci_low: float`, `ci_high: float`);
  `summarize(scores: list[DocScore], n_boot: int = 2000, seed: int = 21) -> dict[str, Summary]` com as métricas
  `type_accuracy`, `field_accuracy`, `invented_field_rate`, `event_recall`, `event_precision`;
  `paired_difference(a: list[DocScore], b: list[DocScore], metric: str, n_boot=2000, seed=21) -> Summary` (bootstrap por documento).

Regras de casamento e de pontuação (não determinadas pelas assinaturas):
- Casa por tipo; dentro do mesmo tipo, `debt_issuance` casa por `issue_number`, `auction_won` por `lot`, os demais pela ordem.
  Evento previsto sem par = `extra_events`; do gabarito sem par = `missed_events`.
- Campo de um par casado: certo se igual (números com tolerância relativa de 0,1%, textos normalizados sem acento e sem maiúsculas).
  `summary` não é pontuado. Séries de dívida casam por `indexer` + ordem.
- **Campo inventado** = previsto com valor, mas `null` no gabarito. `invented_extra` de cada evento soma em `invented_fields`
  e em `predicted_fields`. `invented_field_rate = invented_fields / predicted_fields`.

- [ ] **Passo 1: Testes que falham**

```python
def test_perfect_prediction():
    s = score_document(pred_from(GOLD_DOC), GOLD_DOC)
    assert s.fields_correct == s.fields_total and s.invented_fields == 0 and s.missed_events == s.extra_events == 0

def test_v1_invented_indexer_is_counted():   # o erro real do gpt-oss no experimento 01
    gold = gold_doc([GoldEvent(type="dividend_policy", details=generic("dividend_policy"))])
    s = score_document([pred("dividend_policy", schema_version="v1", invented_extra=1)], gold)
    assert s.invented_fields == 1 and s.predicted_fields >= 1

def test_two_series_mixed_into_one_is_partial(): ...   # gabarito com 2 séries, previsão com 1 → 1 série casada, campos da outra faltando

def test_bootstrap_ci_contains_point_and_is_reproducible():
    a = summarize(SCORES, seed=21); b = summarize(SCORES, seed=21)
    assert a == b and a["field_accuracy"].ci_low <= a["field_accuracy"].value <= a["field_accuracy"].ci_high

def test_paired_difference_of_identical_runs_is_zero():
    d = paired_difference(SCORES, SCORES, "field_accuracy")
    assert d.value == 0 and d.ci_low == 0 and d.ci_high == 0
```

- [ ] **Passo 2:** testes → FALHA.
- [ ] **Passo 3: Implementar** com NumPy (`default_rng(seed)`), métricas agregadas como razão das somas na reamostragem (não média de razões).
- [ ] **Passo 4:** testes → PASSA.
- [ ] **Passo 5: Commit** `feat: pontuação da extração com bootstrap por documento`.

---

### Tarefa 11: Rodada de avaliação e relatório

**Arquivos:**
- Criar: `src/b3tx/eval/run_extraction.py`, `src/b3tx/eval/report.py`, `tests/eval/test_report.py`

**Interfaces:**
- Consome: Tarefas 6, 7, 9 e 10; Langfuse opcional.
- Produz: comando `b3tx eval-extraction --models qwen3-14b,openai/gpt-oss-20b [--schemas v1,v2]`: para cada modelo, roda a
  extração nos documentos do gabarito (cache conforme `LLM_CACHE_MODE`), mede o tempo por documento (fora do modo replay),
  pontua e escreve `docs/resultados/extracao.md` e `docs/resultados/extracao.json`.
  Com Langfuse habilitado, envia cada documento como item do dataset `extraction-gold` e cada rodada como experimento
  `<modelo>-<esquema>`, com as métricas como scores.
- Produz: `render_report(runs: dict[str, dict[str, Summary]], comparison: Summary | None, latency_s: dict[str, float]) -> str`.

O relatório tem, nesta ordem: a **comparação principal** (v1 × v2 no `qwen3-14b`, diferença com intervalo), a tabela por
modelo no esquema v2 (cada métrica como `valor [mín–máx]`, tempo médio) e o aviso de tamanho da amostra (`n = 40 documentos`).

- [ ] **Passo 1: Teste que falha**

```python
def test_report_shows_main_comparison_first_and_intervals():
    md = render_report(RUNS, COMPARISON, {"qwen3-14b": 16.2})
    assert md.index("v1 × v2") < md.index("| Modelo")
    assert "0.82 [0.74–0.89]" in md and "n = 40" in md
```

- [ ] **Passo 2:** teste → FALHA.
- [ ] **Passo 3: Implementar.** Números com 2 casas; o relatório não leva caminho de máquina nem chave.
- [ ] **Passo 4:** `uv run pytest -v` (suíte inteira) → PASSA.
- [ ] **Passo 5: Commit** `feat: rodada de avaliação da extração e relatório`.

---

### Tarefa 12: Rodada real e pontos de controle do Lucas (operacional, sem código novo)

- [ ] **Passo 1:** `uv run b3tx fetch-index --years 2019-2026 && uv run b3tx fetch-docs`. Anotar o total de documentos e de falhas.
- [ ] **Passo 2:** com o LM Studio ligado e o ComfyUI desligado, `LLM_CACHE_MODE=record uv run b3tx extract --model qwen3-14b`.
- [ ] **Passo 3:** `uv run b3tx fetch-treasury && uv run b3tx spreads`. **Contar as séries IPCA.** Se forem menos de 15, parar e
  avisar o Lucas: entra a lista de subsidiárias (regra do design, seção 5.1).
- [ ] **Passo 4 (Lucas):** `uv run b3tx debt-review-template`; conferir cada série em `eval/gold/debt_review.jsonl` contra o
  documento (~30 min), preencher `corrected` quando errada e marcar `verified: true`; rodar `uv run b3tx spreads` de novo.
- [ ] **Passo 5:** `uv run b3tx gold-template`. **Lucas** revisa os 40 documentos em `eval/gold/extraction.jsonl` (~3 h, em sessões de 1 h).
- [ ] **Passo 6:** `LLM_CACHE_MODE=record uv run b3tx eval-extraction --models qwen3-14b,openai/gpt-oss-20b --schemas v1,v2`
  (um modelo por vez na placa). Conferir `docs/resultados/extracao.md`.
- [ ] **Passo 7:** conferir o diff (gravações em `eval/llm_cache/`, gabarito, resultados) atrás de qualquer coisa sensível; commit
  `feat: gabarito revisado, gravações e primeiros resultados da extração`.
- [ ] **Passo 8:** escrever `docs/diario/04-dados-e-extracao.md` com os números reais (documentos, falhas, séries IPCA, comparação
  v1 × v2, modelos) e o que surpreendeu; commit `docs: diário 04, dados e extração`.
