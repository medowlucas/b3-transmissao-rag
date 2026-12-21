"""Event schema v1: the flat schema of experiment 01, kept as-is to compare against v2.

Field names stay in Portuguese, exactly as the models saw them in the experiment.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from b3tx.extract.normalize import parse_date_pt
from b3tx.extract.schemas import AuctionWon, DebtIssuance, DebtSeries, EventDetails, EventType, GenericEvent

TipoV1 = Literal[
    "emissao_divida", "leilao_ganho", "provento", "oferta_acoes", "entrada_operacao", "licenca",
    "mudanca_gestao", "reorganizacao", "recompra", "outro",
]

SYSTEM_PROMPT_V1 = (
    "Voce extrai UM evento corporativo de um comunicado de empresa de transmissao de energia. "
    "Responda so com o JSON pedido. Use null quando o dado nao estiver no texto. Nao invente."
)

_TYPE_MAP = {
    "emissao_divida": EventType.debt_issuance,
    "leilao_ganho": EventType.auction_won,
    "provento": EventType.dividend_policy,
    "oferta_acoes": EventType.share_offering,
    "entrada_operacao": EventType.operation_start,
    "licenca": EventType.license,
    "mudanca_gestao": EventType.management_change,
    "reorganizacao": EventType.reorganization,
    "recompra": EventType.buyback,
    "outro": EventType.other,
}
_INDEXER_MAP = {"CDI": "CDI", "IPCA": "IPCA", "prefixado": "fixed"}


class EventV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tipo: TipoV1
    data_evento: str | None = Field(description="AAAA-MM-DD")
    resumo: str = Field(description="uma frase em portugues")
    valor_brl: float | None = Field(description="valor principal em reais (ex.: 850000000)")
    indexador: Literal["CDI", "IPCA", "prefixado"] | None
    spread_aa_pct: float | None = Field(description="sobretaxa ao ano em %, so para divida")
    taxa_fixa_aa_pct: float | None


def v1_to_v2(e: EventV1) -> tuple[EventType, EventDetails, int]:
    """Convert a v1 answer to v2. Returns the type, the details and how many debt fields were
    filled on an event that is not debt (counted as invented)."""
    t = _TYPE_MAP[e.tipo]
    debt_fields = sum(v is not None for v in (e.indexador, e.spread_aa_pct, e.taxa_fixa_aa_pct))
    when = parse_date_pt(e.data_evento)
    if t == EventType.debt_issuance:
        series = []
        if e.indexador is not None:
            series.append(DebtSeries(
                indexer=_INDEXER_MAP[e.indexador], spread_pct=e.spread_aa_pct, fixed_rate_pct=e.taxa_fixa_aa_pct,
                maturity=None, amount_brl=e.valor_brl, incentivized=None,
            ))
        return t, DebtIssuance(type="debt_issuance", issue_number=None, bookbuilding_date=when, series=series), 0
    if t == EventType.auction_won:
        # v1 had no auction fields: everything v2 asks for is missing, which is the point of the comparison.
        details = AuctionWon(type="auction_won", auction=None, lot=None, annual_revenue_brl=None,
                             discount_pct=None, capex_brl=None)
        return t, details, debt_fields
    return t, GenericEvent(type=t.value, event_date=when, summary=e.resumo), debt_fields
