from datetime import date

import pytest

from b3tx.cvm.index import Filing
from b3tx.extract.pipeline import ExtractedEvent
from b3tx.extract.schemas import AuctionWon, DebtIssuance, DebtSeries, EventMention, EventType
from b3tx.rag.chunks import Chunk


def make_filing(fid: str = "F1", company: str = "TAESA", category: str = "Fato Relevante", subject: str = "x",
                delivered: date = date(2024, 4, 16)) -> Filing:
    return Filing(protocol=fid, version=1, cvm_code="20257", company_key=company, category=category, type="",
                  subject=subject, reference_date=None, delivered=delivered, url=f"http://cvm/{fid}")


def debt_event(filing_id: str = "F1-v1", model: str = "qwen3-14b", index: int = 0) -> ExtractedEvent:
    details = DebtIssuance(type="debt_issuance", issue_number=15, bookbuilding_date=date(2024, 4, 16), series=[
        DebtSeries(indexer="CDI", spread_pct=0.63, fixed_rate_pct=None, maturity=None, amount_brl=None, incentivized=False),
        DebtSeries(indexer="IPCA", spread_pct=5.8438, fixed_rate_pct=None, maturity=date(2034, 4, 15), amount_brl=None,
                   incentivized=True),
    ])
    return ExtractedEvent(filing_id=filing_id, company_key="TAESA", index=index,
                          mention=EventMention(type=EventType.debt_issuance, quote="15ª emissão", page=1),
                          details=details, evidence_ok=True, model=model, schema_version="v2")


def auction_event(filing_id: str = "F2-v1", model: str = "qwen3-14b", index: int = 0) -> ExtractedEvent:
    details = AuctionWon(type="auction_won", auction="02/2024", lot="3", annual_revenue_brl=17_760_000.0,
                         discount_pct=53.45, capex_brl=None)
    return ExtractedEvent(filing_id=filing_id, company_key="TAESA", index=index,
                          mention=EventMention(type=EventType.auction_won, quote="lote 3", page=1),
                          details=details, evidence_ok=True, model=model, schema_version="v2")


@pytest.fixture
def ev_debt() -> ExtractedEvent:
    return debt_event()


@pytest.fixture
def ev_auction() -> ExtractedEvent:
    return auction_event()


def make_chunk(cid: str, text: str, company: str = "TAESA", delivered: date = date(2024, 1, 1), page: int = 1,
               filing_id: str | None = None, subject: str = "Comunicado") -> Chunk:
    return Chunk(id=cid, filing_id=filing_id or f"{cid}-v1", company_key=company, delivered=delivered,
                 category="Comunicado ao Mercado", subject=subject, url=f"http://cvm/{cid}", page=page, text=text)
