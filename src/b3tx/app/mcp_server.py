"""MCP server: the filings, the events and the debt spread, as tools for any MCP client.

Runs on stdio (`uv run b3tx mcp`) and needs no model: the search is BM25 over the snapshot, and the events and spreads
are the ones the screen shows. Example: `claude mcp add b3tx -- uv run --directory <repo> b3tx mcp`.
"""

from datetime import date

from mcp.server.mcpserver import MCPServer

from b3tx.app.snapshot import AppData
from b3tx.companies import COMPANIES
from b3tx.extract.schemas import EventType
from b3tx.rag.chunks import SHORT_NAMES, Chunk
from b3tx.rag.lexical import BM25Index
from b3tx.rag.search import SearchFilter

INSTRUCTIONS = ("Documentos públicos (fatos relevantes e comunicados à CVM) de três transmissoras de energia: Taesa "
                "(TAESA), ISA Energia, ex-CTEEP (ISA) e Alupar (ALUPAR), de 2019 em diante. Cite sempre o documento e "
                "a página. Não faça recomendação de investimento.")
MAX_EVENTS = 200


YEAR_MIN, YEAR_MAX = 1900, 2100


def _check_years(*years: int | None) -> None:
    for y in years:
        if y is not None and not YEAR_MIN <= y <= YEAR_MAX:
            raise ValueError(f"ano fora de {YEAR_MIN}–{YEAR_MAX}: {y}")


def _years(start_year: int | None, end_year: int | None):
    _check_years(start_year, end_year)
    return lambda d: (start_year is None or d.year >= start_year) and (end_year is None or d.year <= end_year)


# Other ways a client may name a company: the screen's names and the former name of ISA Energia.
_ALIASES = {**{k.casefold(): k for k in COMPANIES}, **{v.casefold(): k for k, v in SHORT_NAMES.items()},
            "isa energia": "ISA", "cteep": "ISA"}


def _company_key(company: str | None) -> str | None:
    """TAESA, taesa or Taesa all mean TAESA; an unknown name is an error, never an empty answer."""
    if company is None or not company.strip():
        return None
    key = _ALIASES.get(company.strip().casefold())
    if key is None:
        raise ValueError(f"empresa desconhecida: {company!r}; use TAESA, ISA ou ALUPAR")
    return key


def _event_type(event_type: str | None) -> str | None:
    if event_type is None or not event_type.strip():
        return None
    value = event_type.strip().casefold()
    if value not in {t.value for t in EventType}:
        raise ValueError(f"tipo de evento desconhecido: {event_type!r}; use um de "
                         + ", ".join(t.value for t in EventType))
    return value


def _name(company_key: str) -> str:
    return SHORT_NAMES.get(company_key, company_key)


def search_documents(index: BM25Index, chunks_by_id: dict[str, Chunk], query: str, company: str | None = None,
                     start_year: int | None = None, end_year: int | None = None, k: int = 5) -> list[dict]:
    _check_years(start_year, end_year)
    company = _company_key(company)
    flt = SearchFilter(companies=frozenset([company]) if company else None,
                       start=date(start_year, 1, 1) if start_year is not None else None,
                       end=date(end_year, 12, 31) if end_year is not None else None)
    out = []
    for h in index.search(query, max(1, min(k, 20)), flt):
        c = chunks_by_id[h.chunk_id]
        out.append({"company": _name(c.company_key), "date": c.delivered.isoformat(), "subject": c.subject,
                    "page": c.page, "url": c.url, "text": c.text})
    return out


def list_events(data: AppData, company: str | None = None, event_type: str | None = None,
                start_year: int | None = None, end_year: int | None = None) -> list[dict]:
    in_years = _years(start_year, end_year)
    company, event_type = _company_key(company), _event_type(event_type)
    return [{**e.model_dump(mode="json"), "company": _name(e.company_key)} for e in data.events
            if (company is None or e.company_key == company) and (event_type is None or e.event_type == event_type)
            and in_years(e.delivered)][:MAX_EVENTS]


def debt_spread(data: AppData, company: str | None = None) -> list[dict]:
    company = _company_key(company)
    return [{**s.model_dump(mode="json"), "company": _name(s.company_key)} for s in data.spreads
            if s.indexer == "IPCA" and s.spread_over_ntnb_pct is not None
            and (company is None or s.company_key == company)]


def create_server(data: AppData, chunks: list[Chunk]) -> MCPServer:
    server = MCPServer(name="b3-transmissao-rag", instructions=INSTRUCTIONS)
    index, by_id = BM25Index(chunks), {c.id: c for c in chunks}

    @server.tool(name="search_documents")
    def _search(query: str, company: str | None = None, start_year: int | None = None, end_year: int | None = None,
                k: int = 5) -> list[dict]:
        """Busca trechos dos documentos (BM25). company: TAESA, ISA ou ALUPAR. Devolve documento, data, página,
        link para a CVM e o texto do trecho."""
        return search_documents(index, by_id, query, company, start_year, end_year, k)

    @server.tool(name="list_events")
    def _events(company: str | None = None, event_type: str | None = None, start_year: int | None = None,
                end_year: int | None = None) -> list[dict]:
        """Eventos extraídos por um modelo local (podem ter erros: confira a citação). event_type: auction_won,
        debt_issuance, reorganization, operation_start, license, share_offering, management_change,
        dividend_policy, buyback, other. Até 200 eventos."""
        return list_events(data, company, event_type, start_year, end_year)

    @server.tool(name="debt_spread")
    def _spread(company: str | None = None) -> list[dict]:
        """Debêntures em IPCA conferidas à mão: taxa da série, NTN-B de vencimento mais próximo na data do
        bookbuilding e o spread em pontos percentuais. approximated = a série não tem vencimento
        registrado (usa a NTN-B mais próxima de 10 anos) ou a NTN-B vence a mais de 2 anos dela."""
        return debt_spread(data, company)

    return server
