"""The screen's JSON API and the static page, in one FastAPI process."""

from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from b3tx.app.ask import YEAR_MAX, YEAR_MIN, Asker, AskRequest, AskResult, ModelBadAnswer, ModelOffline
from b3tx.app.links import safe_url
from b3tx.app.snapshot import AppData
from b3tx.companies import COMPANIES

STATIC_DIR = Path(__file__).parent / "static"
OFFLINE = "O modelo local não respondeu. Ligue o LM Studio com o modelo carregado, ou use o modo demonstração."
BAD_ANSWER = "O modelo local respondeu fora do formato esperado. Tente de novo ou reformule a pergunta."


def _years(start: int | None, end: int | None):
    if start is not None and end is not None and start > end:
        raise HTTPException(400, "o ano inicial é maior que o final")
    return lambda d: (start is None or d.year >= start) and (end is None or d.year <= end)


def _company(company: str | None):
    if company is not None and company not in COMPANIES:
        raise HTTPException(400, f"empresa desconhecida: {company}")
    return lambda key: company is None or key == company


def create_app(data: AppData, asker: Asker | None, demo_questions: list[dict]) -> FastAPI:
    app = FastAPI(title="b3-transmissao-rag")
    links = {e.filing_id: (safe_url(e.url), e.subject) for e in data.events}

    @app.get("/api/timeline")
    def timeline(company: str | None = None, start: int | None = Query(None, ge=YEAR_MIN, le=YEAR_MAX),
                 end: int | None = Query(None, ge=YEAR_MIN, le=YEAR_MAX)) -> dict:
        in_years, in_company = _years(start, end), _company(company)
        spreads = []
        for s in data.spreads:
            if s.indexer != "IPCA" or s.spread_over_ntnb_pct is None:
                continue
            if in_company(s.company_key) and in_years(s.ref_date):
                url, subject = links.get(s.filing_id, (None, None))
                spreads.append({**s.model_dump(mode="json"), "url": url, "subject": subject})
        return {
            "ntnb": [p.model_dump(mode="json") for p in data.ntnb if in_years(p.month)],
            "spreads": spreads,
            "events": [{**e.model_dump(mode="json"), "url": safe_url(e.url)} for e in data.events
                       if in_company(e.company_key) and in_years(e.delivered)],
        }

    @app.get("/api/demo-questions")
    def questions() -> list[dict]:
        return demo_questions

    @app.post("/api/ask")
    def ask(request: AskRequest) -> AskResult:
        for c in request.companies:
            _company(c)
        _years(request.start, request.end)
        if asker is None:
            raise HTTPException(503, OFFLINE)
        try:
            return asker.ask(request)
        except ModelOffline as e:
            raise HTTPException(503, OFFLINE) from e
        except ModelBadAnswer as e:
            raise HTTPException(502, BAD_ANSWER) from e

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app
