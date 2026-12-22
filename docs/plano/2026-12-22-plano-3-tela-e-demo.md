# Plano 3 · Tela, modo demonstração, MCP e README

> **Para quem executa:** use superpowers:executing-plans (ou subagent-driven-development), tarefa por tarefa. Passos com
> caixa (`- [ ]`). Cada tarefa termina com teste verde e commit.

**Objetivo:** quem clona o repositório roda `uv run demo` e vê, sem LM Studio, sem chave e sem baixar nada, o gráfico da
dívida das transmissoras contra o Tesouro IPCA+ com os eventos marcados, e faz perguntas com resposta citada. O README
conta a história com o GIF dessa tela.

**Arquitetura:** um processo FastAPI serve uma página estática (HTML + JS + CSS, ECharts copiado para o repositório, sem
etapa de build) e uma API JSON pequena. Os dados da tela vêm de um retrato versionado em `snapshot/`, gerado a partir do
banco local por um comando. O modo demonstração força `LLM_CACHE_MODE=replay`: perguntas gravadas respondem pelas
gravações; pergunta nova mostra os trechos do BM25 e avisa que a resposta escrita precisa do modelo local. O servidor MCP
reusa as mesmas funções de dados.

**Stack:** FastAPI + uvicorn, ECharts 5 (arquivo `echarts.min.js` no repositório, licença Apache-2.0), SDK oficial `mcp`
(FastMCP), pytest com `fastapi.testclient`.

**Spec:** [docs/design/2026-12-21-design.md](../design/2026-12-21-design.md), seções 5.5, 5.6, 5.7 e 6.

## Restrições globais

- A tela **nunca** recomenda comprar, vender ou manter; o rodapé diz "Dados públicos da CVM e do Tesouro Direto. Não é
  recomendação de investimento."
- Número aproximado ou com data de referência substituta aparece marcado na tela (`approximated`, `ref_date_is_fallback`).
- Funciona offline: nenhum recurso de CDN, nenhuma fonte externa.
- Um processo, sem Node, sem etapa de build. Windows e Linux.
- Rótulos da tela em português; código, rotas e campos em inglês.
- Texto vindo dos documentos entra na página só por `textContent` (nunca `innerHTML`).
- Nada sensível no repositório (mesmas regras dos planos 1 e 2). `snapshot/` total ≤ 15 MB.
- Toda tarefa: `uv run ruff check` e `uv run pytest -q` verdes antes do commit.

## Foco da revisão

1. **Período ou empresa sem dados** (Alupar só tem 3 séries em IPCA; período de 2019 sem emissão): a API devolve listas
   vazias e a tela mostra "Nenhuma emissão em IPCA neste período", sem erro. → Tarefas 3 e 5.
2. **Pergunta digitada que não foi gravada, no modo demonstração:** nunca chama modelo, nunca inventa resposta; devolve
   os trechos do BM25 com o aviso. → Tarefa 4.
3. **LM Studio desligado no modo ao vivo:** a API responde 503 com mensagem em português, não 500 com traceback. → Tarefa 4.
4. **Texto de PDF com `<`, `&` ou aspas no trecho ou no assunto:** aparece como texto, não vira HTML. → Tarefas 3 e 5.
5. **Retrato velho** (os eventos ou spreads do `snapshot/` foram gerados de outro banco): o comando que gera o retrato é
   determinístico (gerar duas vezes dá os mesmos bytes), e o CI confere que a API lê o retrato sem erro. → Tarefa 2.

---

### Tarefa 1: Maquete da tela (portão: o Lucas aprova antes da Tarefa 5)

**Arquivos:**
- Criar: `docs/maquete/index.html` (um arquivo, dados de exemplo embutidos, ECharts por arquivo local)

- [ ] **Passo 1:** montar a maquete com os números reais de `docs/resultados/spreads.csv` (35 séries) e uns 8 eventos de
  exemplo. Layout do design 5.6:
  - topo: seletor de empresa (Taesa, ISA Energia, Alupar, todas) e período (ano inicial e final);
  - gráfico principal: um ponto por série de dívida, com o spread sobre a NTN-B (cor por empresa, forma vazada quando
    `approximated`) e a linha do zero (mesma taxa do Tesouro);
  - painel pequeno acima, no mesmo eixo de tempo: a taxa da NTN-B de referência (dois eixos de valor num gráfico só,
    nunca);
  - marcações verticais dos eventos (leilão, emissão, aquisição) com ícone por tipo;
  - painel do evento clicado: tipo, data, resumo, citação do documento, link para o PDF na CVM;
  - caixa de pergunta embaixo, com 6 a 10 botões de perguntas prontas e a resposta com `[n]` que abre o trecho.
- [ ] **Passo 2:** tirar foto da tela (Edge sem janela) e mostrar ao Lucas com a pergunta: aprova o layout ou o que muda?
- [ ] **Passo 3:** registrar o que mudou na aprovação e fazer o commit `docs: maquete da tela`.

### Tarefa 2: Retrato da tela

**Arquivos:**
- Criar: `src/b3tx/app/__init__.py`, `src/b3tx/app/snapshot.py`
- Modificar: `src/b3tx/cli.py` (comando `app-snapshot`)
- Teste: `tests/app/test_snapshot.py`

**Interfaces:**
- Produz: `TimelineEvent` (pydantic: `filing_id, company_key, delivered: date, event_type, summary, quote, page, url,
  subject`); `NtnbPoint` (`month: date` (dia 1), `rate_pct: float`, `maturity: date`);
  `write_app_snapshot(store, ntnb_csv: Path, spreads_csv: Path, out: Path) -> None`;
  `load_app_snapshot(dir: Path) -> AppData` com `events: list[TimelineEvent]`, `ntnb: list[NtnbPoint]`,
  `spreads: list[SpreadPoint]` (o `SpreadPoint` de `b3tx.spread`).
- Arquivos: `snapshot/events.jsonl.gz` (gzip `mtime=0`), `snapshot/ntnb-monthly.csv`, `snapshot/spreads.csv` (cópia).

- [ ] **Passo 1: testes que falham**
  - `test_events_come_from_the_reference_model_only`: com eventos de `qwen3-14b` e `openai/gpt-oss-20b` no banco de
    teste, o retrato só leva os do `qwen3-14b` v2, ordenados por `(delivered, filing_id, idx)`.
  - `test_ntnb_monthly_uses_the_bond_nearest_ten_years`: com três NTN-B num mês, escolhe a de vencimento mais perto de
    10 anos à frente e tira a média da taxa de compra no mês.
  - `test_snapshot_is_byte_identical_when_written_twice`.
  - `test_load_round_trips`.
- [ ] **Passo 2:** rodar e ver falhar (`ModuleNotFoundError`).
- [ ] **Passo 3:** implementar. A NTN-B mensal usa `load_ntnb` de `b3tx.treasury`; o evento leva `url` e `subject` do
  `Filing`.
- [ ] **Passo 4:** testes verdes; rodar `uv run b3tx app-snapshot` no banco real; conferir tamanho (`du -sh snapshot`).
- [ ] **Passo 5:** commit `feat: retrato da tela (eventos, NTN-B mensal e spreads)`.

### Tarefa 3: API da tela

**Arquivos:**
- Criar: `src/b3tx/app/api.py`
- Modificar: `pyproject.toml` (`fastapi`, `uvicorn` nas dependências)
- Teste: `tests/app/test_api.py`

**Interfaces:**
- Consome: `load_app_snapshot` (Tarefa 2).
- Produz: `create_app(data: AppData, asker: Asker) -> FastAPI`, com rotas:
  - `GET /api/timeline?company=TAESA&start=2019&end=2026` → `{"ntnb": [...], "spreads": [...], "events": [...]}`;
    `company` omitido = todas; anos inclusivos.
  - `GET /api/demo-questions` → lista de `{"id", "question"}`.
  - `POST /api/ask` `{"question", "companies": [...], "start", "end"}` → `AskResult` (Tarefa 4).
  - `GET /` → `static/index.html`; `/static/*` serve a pasta `src/b3tx/app/static/`.

- [ ] **Passo 1: testes que falham** (com `TestClient` e um `AppData` montado à mão)
  - `test_timeline_filters_by_company_and_years`.
  - `test_timeline_empty_period_returns_empty_lists` (foco 1).
  - `test_unknown_company_is_400`.
  - `test_document_text_is_returned_as_plain_json_strings` (um `summary` com `<script>` volta igual, sem escape duplo;
    o escape é da tela).
- [ ] **Passo 2:** ver falhar. **Passo 3:** implementar. **Passo 4:** verde.
- [ ] **Passo 5:** commit `feat: API da tela`.

### Tarefa 4: Perguntas na tela e modo demonstração

**Arquivos:**
- Criar: `src/b3tx/app/ask.py`, `snapshot/demo_questions.json`
- Modificar: `src/b3tx/app/api.py`, `pyproject.toml` (`[project.scripts] demo = "b3tx.app.main:demo"`),
  `src/b3tx/cli.py` (comando `serve`)
- Teste: `tests/app/test_ask.py`

**Interfaces:**
- Produz: `AskResult` (`mode: "answer" | "search_only"`, `answer: str | None`, `sources: list[SourceOut]`,
  `notice: str | None`), `SourceOut` (`n, company, delivered, subject, page, url, text`);
  `Asker` com `ask(question, flt) -> AskResult`; `ModelOffline` (exceção que a API vira 503).
- `demo()`: define `LLM_CACHE_MODE=replay`, carrega retrato e sobe uvicorn em `127.0.0.1:8000`, abre o navegador.
- `b3tx serve`: igual, mas no modo de cache do ambiente (ao vivo com o LM Studio).

- [ ] **Passo 1: testes que falham**
  - `test_recorded_question_answers_from_the_recording` (modelo falso + cache em replay com a gravação certa).
  - `test_unrecorded_question_in_demo_returns_bm25_sources_and_notice_without_calling_a_model` (foco 2): o modelo falso
    levanta se for chamado; `mode == "search_only"`; aviso "A resposta escrita precisa do modelo local ligado
    (LM Studio). Abaixo, os trechos que a busca encontrou."
  - `test_model_offline_is_503_with_portuguese_message` (foco 3): erro de conexão do cliente vira 503.
  - `test_demo_questions_are_all_recorded`: para cada pergunta de `snapshot/demo_questions.json`, a resposta em replay
    sai com `mode == "answer"` (garante que o GIF funciona no clone).
- [ ] **Passo 2:** ver falhar. **Passo 3:** implementar. No modo demonstração a busca é a híbrida; se a pergunta não tem
  vetor gravado (`CacheMiss` na consulta de embeddings) ou a resposta não tem gravação, cai para BM25 só com trechos.
- [ ] **Passo 4 (rodada real):** escolher 8 a 10 perguntas que contam a história (leilão, emissão em IPCA, spread,
  aquisição, recusa de recomendação, uma fora do acervo), gravar com `qwen3-14b` e a busca híbrida
  (`LLM_CACHE_MODE=record`), conferir cada resposta contra o trecho.
- [ ] **Passo 5:** verde; commit `feat: perguntas na tela e modo demonstração` (com as gravações).

### Tarefa 5: Tela

**Arquivos:**
- Criar: `src/b3tx/app/static/index.html`, `app.js`, `style.css`, `vendor/echarts.min.js` (+ `vendor/LICENSE-echarts`)
- Teste: `tests/app/test_static.py`

- [ ] **Passo 1: testes que falham**
  - `test_index_is_served_and_loads_only_local_assets`: `GET /` traz `index.html`; nenhum `src`/`href` começa com
    `http`.
  - `test_app_js_never_uses_innerHTML_with_document_text`: `app.js` não contém `innerHTML` (foco 4; a montagem é por
    `textContent`/`createElement`).
- [ ] **Passo 2:** ver falhar. **Passo 3:** implementar seguindo a maquete aprovada. Estado vazio (foco 1),
  marcação de aproximado e de data substituta, carregando/erro, rodapé com o aviso.
- [ ] **Passo 4:** verde; abrir com `uv run demo`, tirar foto da tela com Edge sem janela e comparar com a maquete.
- [ ] **Passo 5:** commit `feat: tela com gráfico da dívida, eventos e perguntas`.

### Tarefa 6: Servidor MCP (primeiro a sair se atrasar)

**Arquivos:**
- Criar: `src/b3tx/app/mcp_server.py`
- Modificar: `pyproject.toml` (`mcp`), `src/b3tx/cli.py` (comando `mcp`, transporte stdio)
- Teste: `tests/app/test_mcp.py`

**Interfaces:**
- Ferramentas (design 5.7): `search_documents(query, company?, start_year?, end_year?, k=5)` → trechos com documento,
  página e link (BM25, sem modelo); `list_events(company?, event_type?, start_year?, end_year?)`;
  `debt_spread(company?)` → séries com spread, NTN-B de referência e marcações.

- [ ] **Passo 1:** testes que chamam as três funções direto com um `AppData` de teste, mais um que lista as ferramentas
  registradas no servidor. **Passo 2:** ver falhar. **Passo 3:** implementar com FastMCP. **Passo 4:** verde; testar
  conectado ao Claude Code (`claude mcp add b3tx -- uv run b3tx mcp`) com uma pergunta real.
- [ ] **Passo 5:** commit `feat: servidor MCP com busca, eventos e spread`.

### Tarefa 7: README, GIF e fechamento

**Arquivos:**
- Modificar: `README.md`, `.github/workflows/ci.yml`
- Criar: `docs/img/demo.gif`, `docs/diario/06-tela-e-demo.md`

- [ ] **Passo 1:** CI ganha um passo `uv run python -c "from b3tx.app.snapshot import load_app_snapshot; ..."` que carrega
  o retrato (foco 5) — ou um teste que faz isso contra `snapshot/` real, o que for mais simples.
- [ ] **Passo 2:** gravar o GIF (Claude in Chrome, `gif_creator`, no `uv run demo`): trocar empresa, clicar num evento,
  clicar numa pergunta pronta e abrir uma citação. ≤ 8 MB.
- [ ] **Passo 3:** README em português, com resumo curto em inglês no topo:
  - a descoberta da dívida com o gráfico; GIF; como rodar (`uv run demo`, e o modo ao vivo com LM Studio);
  - o que o projeto mostra de engenharia de IA: extração estruturada (esquema v1 × v2), RAG híbrido, avaliação com
    intervalo de confiança, juiz calibrado, gravação e repetição no CI, MCP;
  - as três tabelas de resultado com link para `docs/resultados/`; as ressalvas (gabarito e perguntas revisados por IA e
    aprovados pelo autor; juiz ajustado nas mesmas marcações);
  - "por que não usei Chroma/Pinecone"; arquitetura em um diagrama simples; link para os diários.
- [ ] **Passo 4:** diário 06; revisão final do plano (revisor novo); push.

---

## Trabalho do Lucas

- Aprovar a maquete (Tarefa 1).
- Conferir as 8 a 10 respostas da demonstração (ou pedir pré-revisão; Tarefa 4).
- Opcional: conta no Langfuse e chaves nas variáveis de ambiente, para uma foto da tela do Langfuse no README.
- Escrever o `DECISOES.md` com as próprias palavras (design 6).
