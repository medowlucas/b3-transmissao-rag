from datetime import date

import pytest
from pydantic import TypeAdapter, ValidationError

from b3tx.extract.normalize import fraction_to_pct, parse_date_pt, parse_pct
from b3tx.extract.schema_v1 import EventV1, v1_to_v2
from b3tx.extract.schemas import (
    QUOTE_MAX_CHARS,
    SUMMARY_MAX_CHARS,
    AuctionWon,
    DebtIssuance,
    EventDetails,
    EventMention,
    EventType,
    GenericEvent,
    details_schema,
)


@pytest.mark.parametrize(
    "raw,expected",
    [("6,4986%", 6.4986), ("6.4986", 6.4986), (6.4986, 6.4986), (0.064986, 0.064986), ("0,63%", 0.63), (0.63, 0.63),
     ("53,45 %", 53.45), (None, None), ("", None)],
)
def test_parse_pct(raw, expected):
    if expected is None:
        assert parse_pct(raw) is None
    else:
        assert parse_pct(raw) == pytest.approx(expected)


def test_fraction_from_model_becomes_percentage():
    assert fraction_to_pct(0.064986) == pytest.approx(6.4986)
    assert fraction_to_pct(0.63) == 0.63 and fraction_to_pct(None) is None


@pytest.mark.parametrize(
    "raw,expected",
    [("15 de outubro de 2024", date(2024, 10, 15)), ("2024-10-15", date(2024, 10, 15)),
     ("15/10/2024", date(2024, 10, 15)), ("1º de março de 2024", date(2024, 3, 1)),
     ("", None), (None, None), ("sem data", None)],
)
def test_parse_date_pt(raw, expected):
    assert parse_date_pt(raw) == expected


def test_generic_event_rejects_debt_fields():
    with pytest.raises(ValidationError):
        GenericEvent.model_validate({"type": "dividend_policy", "summary": "x", "event_date": None, "indexer": "CDI"})


def test_generic_event_does_not_accept_debt_type():
    with pytest.raises(ValidationError):
        GenericEvent.model_validate({"type": "debt_issuance", "summary": "x", "event_date": None})


def test_debt_issuance_with_two_series():
    d = DebtIssuance.model_validate({
        "type": "debt_issuance", "issue_number": 15, "bookbuilding_date": "2024-04-16",
        "series": [
            {"indexer": "CDI", "spread_pct": "0,63%", "fixed_rate_pct": None, "maturity": None, "amount_brl": None,
             "incentivized": False},
            {"indexer": "IPCA", "spread_pct": 5.8438, "fixed_rate_pct": None, "maturity": None, "amount_brl": None,
             "incentivized": True},
        ],
    })
    assert [s.spread_pct for s in d.series] == [0.63, 5.8438]
    assert d.bookbuilding_date == date(2024, 4, 16)


def test_event_details_union_picks_model_by_type():
    adapter = TypeAdapter(EventDetails)
    auction = adapter.validate_python({"type": "auction_won", "auction": "02/2024", "lot": "3",
                                       "annual_revenue_brl": 17760000.0, "discount_pct": "53,45%", "capex_brl": None})
    assert isinstance(auction, AuctionWon) and auction.discount_pct == 53.45
    generic = adapter.validate_python({"type": "buyback", "event_date": "2024-08-01", "summary": "recompra"})
    assert isinstance(generic, GenericEvent)


def test_details_schema_by_type():
    assert details_schema(EventType.debt_issuance) is DebtIssuance
    assert details_schema(EventType.auction_won) is AuctionWon
    assert details_schema(EventType.license) is GenericEvent


def test_v1_non_debt_event_with_indexer_counts_invented_fields():
    t, details, invented = v1_to_v2(EventV1(tipo="provento", data_evento="2024-05-08", resumo="x", valor_brl=None,
                                            indexador="CDI", spread_aa_pct=None, taxa_fixa_aa_pct=None))
    assert t == EventType.dividend_policy and invented == 1
    assert isinstance(details, GenericEvent) and details.event_date == date(2024, 5, 8)


def test_v1_debt_event_becomes_one_series():
    t, details, invented = v1_to_v2(EventV1(tipo="emissao_divida", data_evento="2024-10-15", resumo="x",
                                            valor_brl=850e6, indexador="IPCA", spread_aa_pct=6.4986,
                                            taxa_fixa_aa_pct=None))
    assert t == EventType.debt_issuance and invented == 0
    (series,) = details.series
    assert (series.indexer, series.spread_pct, series.amount_brl) == ("IPCA", 6.4986, 850e6)


def test_v1_prefixado_maps_to_fixed():
    _, details, _ = v1_to_v2(EventV1(tipo="emissao_divida", data_evento=None, resumo="x", valor_brl=None,
                                     indexador="prefixado", spread_aa_pct=None, taxa_fixa_aa_pct=12.5))
    assert details.series[0].indexer == "fixed" and details.series[0].fixed_rate_pct == 12.5


def test_free_text_fields_have_a_length_cap_for_the_model():
    # the cap goes to the model's JSON schema, so generation must close the field instead of looping
    summary = GenericEvent.model_json_schema()["properties"]["summary"]
    quote = EventMention.model_json_schema()["properties"]["quote"]
    assert summary["maxLength"] == SUMMARY_MAX_CHARS == 300
    assert quote["maxLength"] == QUOTE_MAX_CHARS == 400


def test_long_text_stored_before_the_cap_still_loads():
    old = GenericEvent(type="other", event_date=None, summary="x" * 1000)
    assert len(GenericEvent.model_validate(old.model_dump()).summary) == 1000


def test_debt_series_indexer_may_be_null_when_the_document_does_not_say():
    # the prompt asks for null when a field is absent; a required indexer forced the model to invent one
    series = DebtIssuance.model_json_schema()["$defs"]["DebtSeries"]["properties"]["indexer"]
    assert {"type": "null"} in series["anyOf"]
    assert TypeAdapter(EventDetails).validate_python(
        {"type": "debt_issuance", "issue_number": 7, "bookbuilding_date": None,
         "series": [{"indexer": None, "spread_pct": None, "fixed_rate_pct": None, "maturity": None,
                     "amount_brl": None, "incentivized": None}]}
    ).series[0].indexer is None
