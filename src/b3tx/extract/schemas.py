"""Event schema v2: the model first lists the events, then fills a schema chosen by event type.

Debt fields only exist on debt events, so the model has nowhere to put an invented rate.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from b3tx.extract.normalize import parse_date_pt, parse_pct


class EventType(StrEnum):
    debt_issuance = "debt_issuance"
    auction_won = "auction_won"
    operation_start = "operation_start"
    license = "license"
    share_offering = "share_offering"
    dividend_policy = "dividend_policy"
    buyback = "buyback"
    management_change = "management_change"
    reorganization = "reorganization"
    other = "other"


# Length caps sent to the model in the JSON schema only (not validated), so the grammar forces the
# field to close: without them qwen3-14b looped on the summary until the token limit (82 of 571 docs).
SUMMARY_MAX_CHARS = 300
QUOTE_MAX_CHARS = 400


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EventMention(_Strict):
    type: EventType
    quote: str = Field(description="Exact sentence copied from the document that announces the event",
                       json_schema_extra={"maxLength": QUOTE_MAX_CHARS})
    page: int = Field(description="1-based page where the quote is")


class DocumentEvents(_Strict):
    events: list[EventMention]


class DebtSeries(_Strict):
    indexer: Literal["IPCA", "CDI", "fixed"] | None = Field(description="null when the document does not say")
    spread_pct: float | None = Field(description="Yearly spread over the indexer, in percent (IPCA + 6.4986 -> 6.4986)")
    fixed_rate_pct: float | None = Field(description="Yearly fixed rate in percent, only for fixed-rate series")
    maturity: date | None
    amount_brl: float | None = Field(description="Amount of this series in reais")
    incentivized: bool | None = Field(description="True for incentivized debentures (Lei 12.431)")

    _pct = field_validator("spread_pct", "fixed_rate_pct", mode="before")(parse_pct)
    _date = field_validator("maturity", mode="before")(parse_date_pt)


class DebtIssuance(_Strict):
    type: Literal["debt_issuance"]
    issue_number: int | None = Field(description="Number of the issue, e.g. 15 for the 15th issue")
    bookbuilding_date: date | None
    series: list[DebtSeries]

    _date = field_validator("bookbuilding_date", mode="before")(parse_date_pt)


class AuctionWon(_Strict):
    type: Literal["auction_won"]
    auction: str | None = Field(description="Auction number, e.g. 02/2024")
    lot: str | None
    annual_revenue_brl: float | None = Field(description="Winning annual allowed revenue (RAP) in reais")
    discount_pct: float | None = Field(description="Discount (deságio) in percent")
    capex_brl: float | None = Field(description="Estimated investment in reais")

    _pct = field_validator("discount_pct", mode="before")(parse_pct)


GenericType = Literal[
    "operation_start", "license", "share_offering", "dividend_policy", "buyback", "management_change",
    "reorganization", "other",
]


class GenericEvent(_Strict):
    type: GenericType
    event_date: date | None
    summary: str = Field(description="One sentence in Portuguese", json_schema_extra={"maxLength": SUMMARY_MAX_CHARS})

    _date = field_validator("event_date", mode="before")(parse_date_pt)


EventDetails = Annotated[DebtIssuance | AuctionWon | GenericEvent, Field(discriminator="type")]


def details_schema(t: EventType) -> type[BaseModel]:
    if t == EventType.debt_issuance:
        return DebtIssuance
    if t == EventType.auction_won:
        return AuctionWon
    return GenericEvent
